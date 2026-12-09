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
import contextlib
import json
import logging
import os
import re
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

# ── item 4d / fix cluster G — the DURABLE containment-kill append ──────────
#
# THE SEAM HAS LANDED (fix cluster G): the shared durable-channel module is
# ``daemon/services/observer_channel/``.  This module lives OUTSIDE the
# frozen ``ram_guard`` package (arch §7 — the package imports NOTHING from
# ``daemon/``), so it MAY name the seam — and it DOES: every durable write
# this lane performs goes through the SEAM'S OWN primitives (its lock, its
# shape check, its rotation rule, its append primitive and its atomic
# replace).  There is NO second writer with a weaker discipline: **the
# fallback IS the seam**, so the two writers can never disagree.
#
# THE ORDER (item 4d) is unchanged: the durable record is WRITTEN AND
# FSYNCED BEFORE the kill is issued, OUTSIDE the guard's lock.  The write's
# SUCCESS is not the guarantee — the ORDER is.  A failed append is counted
# (``ram_containment_event_failures``) and logged, and the kill STILL
# proceeds.

#: The containment-kill kind in the SEAM's vocabulary — the seam's slug
#: grammar (``^[a-z][a-z0-9_]{0,63}$``) has NO hyphen, so the channel's
#: kind is the underscore form.
SEAM_KIND_CONTAINMENT_KILL = "containment_kill"

#: The CORRECTION kind — the record that says the kill did NOT happen.
#: **The underscore form is the ONLY legal one**: the seam's kind regex has
#: no hyphen, so ``containment-kill-unsuccessful`` would be REFUSED by the
#: channel (fix cluster G, N1).
SEAM_KIND_CONTAINMENT_KILL_UNSUCCEEDED = "containment_kill_unsucceeded"

#: The seam's kind slug grammar — the CHANNEL's own regex.
SEAM_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

#: The legacy HYPHENATED spellings → the legal underscore slug.  A record
#: written before the rename still maps to a kind the channel ACCEPTS.
_LEGACY_KIND_SPELLINGS = {
    "containment-kill": SEAM_KIND_CONTAINMENT_KILL,
    "containment-kill-unsucceeded": SEAM_KIND_CONTAINMENT_KILL_UNSUCCEEDED,
}


def seam_kind_for(record: Mapping[str, Any]) -> str:
    """The CHANNEL's kind slug for a lane record.

    The lane's ``kind`` is carried through — a CORRECTION record keeps its
    OWN kind (``containment_kill_unsucceeded``) so the channel can never
    read a failed kill as a successful one (fix cluster G, N1).  A kind the
    seam's grammar would REFUSE is normalised (the legacy hyphenated
    spelling) or, failing that, falls back to the containment-kill kind.
    """
    raw = str(record.get("kind") or "").strip()
    if not raw:
        return SEAM_KIND_CONTAINMENT_KILL
    raw = _LEGACY_KIND_SPELLINGS.get(raw, raw)
    if SEAM_KIND_RE.match(raw):
        return raw
    return SEAM_KIND_CONTAINMENT_KILL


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

    **The OUTCOME travels too (fix cluster G, N1).**  A correction record
    (the kill could NOT be issued) carries ``outcome`` — it is folded
    into the marker as ``outcome:<status>:<reason>`` — AND it keeps its
    OWN kind.  Before this fix the mapper hard-coded the kind and DROPPED
    the outcome, so a correction record and a real kill were INDISTINGUISH-
    ABLE on the channel: the durable ledger asserted a kill that never
    happened.  That was the one thing the correction record exists to
    prevent (the Dec-7 class: ``members_killable: 0`` published
    ``KILLED``).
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
    outcome = record.get("outcome")
    if outcome:
        marker_parts.append("outcome:%s" % outcome)
    marker = "|".join(marker_parts) or SEAM_KIND_CONTAINMENT_KILL
    return {
        "ts": str(record.get("ts") or ""),
        "kind": seam_kind_for(record),
        "event_id": uuid.uuid4().hex,
        "instance_id": str(record.get("instance_id") or "unknown"),
        "lane": str(record.get("lane") or "unknown"),
        "steps_used": 0,
        "budget": int(record.get("reserved_bytes") or 0),
        "ceiling": int(record.get("limit_bytes") or 0),
        "marker": marker[:256],
        "evidence": str(record.get("evidence") or "unknown")[:512],
    }


# ── the SEAM's primitives, used by this lane's fallback writers ────────────
#
# The seam's writer is stdlib-only and its primitives are the CANONICAL
# discipline.  The fallback writers below use them AS IS — the same lock,
# the same shape check, the same rotation rule, the same atomic replace —
# so "the fallback" is not a weaker copy of the seam but the seam itself.


def _seam_writer():
    """The shared channel's writer module (imported lazily, only here)."""
    from daemon.services.observer_channel import writer as seam_writer

    return seam_writer


@contextlib.contextmanager
def _seam_lock(directory: Path):
    """The seam's LOAD-BEARING advisory lock.

    An ``fcntl.flock(LOCK_EX)`` on the channel DIRECTORY's own descriptor
    — no extra lock file, and the lock serialises the append + rotation
    sequence across threads AND processes.  Yields ``False`` when the lock
    could NOT be taken: the caller MUST refuse (an unlocked write would
    race a concurrent rotation and silently lose a fresh line).
    """
    try:
        import fcntl
    except ImportError:  # pragma: no cover - POSIX only
        yield False
        return
    try:
        dir_fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        yield False
        return
    acquired = False
    try:
        try:
            fcntl.flock(dir_fd, fcntl.LOCK_EX)
            acquired = True
        except OSError:
            acquired = False
        yield acquired
    finally:
        if acquired:
            try:
                fcntl.flock(dir_fd, fcntl.LOCK_UN)
            except OSError:  # pragma: no cover - defensive
                pass
        os.close(dir_fd)


def _seam_path_refusal(path: Path, allow_tmp: bool) -> Optional[str]:
    """Why the seam would REFUSE this path (``None`` ⇒ acceptable).

    Rule A (a ``releases/`` subtree) is ABSOLUTE.  Rule B (a tmpfs) is
    relaxed ONLY by the ``allow_tmp`` TEST SEAM — the same relaxation the
    shared channel itself grants its ``install_root`` seam (house rule
    D10: an instrument in ``/tmp`` dies with the evidence).
    """
    seam = _seam_writer()
    try:
        resolved = Path(path).expanduser().resolve()
    except (OSError, ValueError, RuntimeError):
        return "the path could not be resolved"
    if seam.RELEASES_DIRNAME in resolved.parts:
        return "the path is inside a releases/ subtree — retention deletes it"
    if not allow_tmp and seam._is_volatile_tmp(resolved):
        return "the path is under a volatile (tmpfs) directory"
    return None


def make_durable_appender(
    *, path: Any = None, channel: Any = None, allow_tmp: bool = False
) -> DurableAppend:
    """Build the file-backed durable appender (the composition root's seam).

    ``path`` is the channel's ``events.jsonl`` — ONE line per record,
    appended and ``fsync``ed, beside the budget snapshot so the whole
    durable surface lives in ONE install-tree directory.

    **There is exactly ONE writer discipline (fix cluster G, M1).**  When
    a ``channel`` is injected, the record goes through the shared
    channel's append API.  When it is not, the fallback uses the SEAM'S
    OWN primitives — its shape check, its LOAD-BEARING lock, its rotation
    rule and its append primitive — so the fallback is NOT a silent
    downgrade: it is the same discipline, reached a different way.  (The
    old fallback took NO lock, applied NO shape check and serialised with
    ``json.dumps(..., default=str)`` — a fallback stringifier can only
    ever leak an object's repr, and the seam says so in as many words.)

    ``None`` (or an empty value) degrades to PERMANENT ``False`` — visible
    on the ``ram_containment_event_failures`` counter, never a raise into
    the lane.
    """

    target: Optional[Path] = None
    if path:
        target = Path(path).expanduser()

    def _append(record: Mapping[str, Any]) -> bool:
        mapped = seam_event_record(record)
        if channel is not None:
            # The SHARED CHANNEL's append API: ONE append + fsync, the seam
            # owns the ROTATION, and the seam's ALLOW-LIST makes "no env /
            # no command line / no payload" structural.
            try:
                result = channel.append_record(mapped)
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
        seam = _seam_writer()
        # The seam's OWN shape check — the same allow-list the channel
        # applies, so a record the channel would refuse never reaches the
        # file.
        violation = seam._validate_event_record(mapped)
        if violation is not None:
            logger.error(
                "ram-guard: the durable containment-kill record was REFUSED "
                "by the shared channel's shape check (%s at %s, shape=%s) — "
                "the kill STILL proceeds; the ORDER is the guarantee",
                getattr(violation, "reason", "unknown"),
                getattr(violation, "pointer", "$"),
                getattr(violation, "shape", "unknown"),
            )
            return False
        if target.name != seam.EVENTS_FILENAME:
            logger.error(
                "ram-guard: the durable containment-kill fallback REFUSES "
                "the file %s — the ledger's file name is the channel's "
                "(%s); two names would mean two writers",
                target.name,
                seam.EVENTS_FILENAME,
            )
            return False
        parent = target.parent
        refusal = _seam_path_refusal(parent, allow_tmp)
        if refusal is not None:
            logger.error(
                "ram-guard: the durable containment-kill fallback REFUSES "
                "%s (%s) — the kill STILL proceeds; the ORDER is the "
                "guarantee",
                parent,
                refusal,
            )
            return False
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error(
                "ram-guard: the durable containment-kill directory %s could "
                "not be created (%s) — the kill STILL proceeds; the ORDER is "
                "the guarantee",
                parent,
                type(exc).__name__,
            )
            return False
        line = json.dumps(mapped, separators=(",", ":"), sort_keys=False).encode(
            "utf-8"
        ) + b"\n"
        with _seam_lock(parent) as locked:
            if not locked:
                logger.error(
                    "ram-guard: the durable containment-kill advisory lock is "
                    "UNAVAILABLE — refusing to append unlocked; the kill "
                    "STILL proceeds; the ORDER is the guarantee"
                )
                return False
            try:
                # The seam's ROTATION rule — the ledger is bounded, and the
                # rotation is the SEAM's (one generation, events.jsonl.1).
                if seam._count_lines(target) >= seam.DEFAULT_MAX_EVENT_LINES:
                    seam._replace(target, parent / seam.ROTATED_EVENTS_FILENAME)
                    seam._fsync_dir(parent)
                seam._append_line(target, line)
            except OSError as exc:
                logger.error(
                    "ram-guard: the durable containment-kill record was NOT "
                    "appended to %s (%s) — the kill STILL proceeds; the ORDER "
                    "is the guarantee, not the write's success",
                    target,
                    type(exc).__name__,
                )
                return False
        return True

    return _append


def make_durable_snapshot_writer(path: Any, *, allow_tmp: bool = False):
    """Build the SEAM-BACKED snapshot writer (fix cluster G, M1).

    The publisher's fallback is NOT a second writer with a weaker
    discipline: this writer uses the SEAM'S OWN primitives — its
    metadata-only shape check, its LOAD-BEARING advisory lock, its atomic
    replace (the ``.<name>.tmp-<32 hex>`` temp shape its stale-temp reaper
    recognises) and its directory fsync.  ``default=str`` is DELIBERATELY
    ABSENT: a fallback stringifier could only ever leak an object's repr.

    The writer REFUSES rather than degrades: a refused shape, an
    unavailable lock, a volatile path or an unserialisable document all
    return ``False`` — the publisher counts the failure and says so.
    """
    target = Path(path).expanduser()

    def _write(document: Mapping[str, Any]) -> bool:
        seam = _seam_writer()
        violation = seam._scan_value(document, pointer="$")
        if violation is not None:
            logger.error(
                "ram-guard: the budget snapshot was REFUSED by the shared "
                "channel's shape check (%s at %s, shape=%s) — the observer's "
                "read-side is degraded",
                getattr(violation, "reason", "unknown"),
                getattr(violation, "pointer", "$"),
                getattr(violation, "shape", "unknown"),
            )
            return False
        try:
            data = json.dumps(
                document, sort_keys=True, indent=2, ensure_ascii=True
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            logger.error(
                "ram-guard: the budget snapshot is NOT serialisable (%s) — "
                "the observer's read-side is degraded",
                type(exc).__name__,
            )
            return False
        if len(data) > seam.MAX_SNAPSHOT_BYTES:
            logger.error(
                "ram-guard: the budget snapshot exceeds the channel's size "
                "cap (%d bytes) — the observer's read-side is degraded",
                seam.MAX_SNAPSHOT_BYTES,
            )
            return False
        parent = target.parent
        refusal = _seam_path_refusal(parent, allow_tmp)
        if refusal is not None:
            logger.error(
                "ram-guard: the budget snapshot REFUSES %s (%s) — the "
                "observer's read-side is degraded",
                parent,
                refusal,
            )
            return False
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error(
                "ram-guard: the budget snapshot directory %s could not be "
                "created (%s) — the observer's read-side is degraded",
                parent,
                type(exc).__name__,
            )
            return False
        with _seam_lock(parent) as locked:
            if not locked:
                logger.error(
                    "ram-guard: the budget snapshot's advisory lock is "
                    "UNAVAILABLE — refusing to write unlocked; the "
                    "observer's read-side is degraded"
                )
                return False
            try:
                seam._atomic_write_bytes(target, data)
            except OSError as exc:
                logger.error(
                    "ram-guard: the budget snapshot was NOT written to %s "
                    "(%s) — the observer's read-side is degraded",
                    target,
                    type(exc).__name__,
                )
                return False
        return True

    return _write
