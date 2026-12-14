"""schedule-fire-watch — the ONE place that arms the CREATOR's watch for a fire.

``arm_creator_watch`` is the single decision point that answers "does this
schedule fire arm a ``job_watchers`` row on behalf of the schedule's CREATOR
instance?" and, when the answer is yes, writes that row. It mirrors
``job_create(agent_id, message, watch=True)`` (``daemon/tools/job_queue.py``):
ONE row per fire, keyed by the fire's OWN work id, TERMINAL events only, and
NEVER raising into the fire path.

The contract it implements (planning decisions D1/D2/D3/D7, interface I-2):

* **D1 — the watcher IS the creator.** The row is
  ``(job_id = the fire's work handle, instance_id = creator_instance_id)``.
  A schedule with NO creator arms NOTHING — never a dangling watch, never a
  placeholder watcher. (A REST-created schedule carries no
  ``creator_instance_id``: the REST sentinel is suppressed at capture time,
  and the key is immutable afterwards.)
* **D2 — the gate is IDENTITY, not instance mode.** A watch is armed iff
  ``creator != recipient``, where the recipient is the instance the fire
  actually dispatches into. ``new_instance`` fires into a FRESH instance ⇒
  ARMED. A ``reuse_instance`` self-alarm fires INTO the creator ⇒ NOT armed
  (the creator IS the actor; a terminal event fired back into its own turn
  is a self-echo). The gate is dynamic, not mode-based: a ``reuse_instance``
  schedule re-mapped onto a different instance IS armed, because the work
  ran elsewhere and the creator must learn the outcome.
* **D3 — arm at fire time, per fire, terminal events only.** Each fire mints
  a FRESH uuid4, so arming is naturally delta-arm: one row per fire, no
  replay, no accumulation across fires of the same schedule. The event set is
  ``ALL_TERMINAL_STATES`` — deliberately NOT the ``job_create`` default
  (``ALL_WATCHABLE_EVENTS`` also carries ``in_progress`` + the four mid-flight
  QA events, which this lane does not want).
* **D7 — the arm happens BEFORE the job becomes dispatchable.** The
  dispatch-bus notification fires INSIDE ``job_queue_service.enqueue``, so an
  arm after that point can miss a fast-failing job. The caller pre-generates
  the id, arms here, and passes the SAME id down as the job's ``work_id``.
  The ``job_watchers.job_id`` FK was deliberately removed, so arming before
  the job row exists is legal; ``job_watchers.instance_id`` KEEPS its FK, so
  the creator must exist as an instance row (a terminal/COMPLETED creator
  still does — the delivery path revives it).

FAIL-OPEN BY CONSTRUCTION: every exit is guarded. A missing watcher
repository, a full watch list, or any unexpected exception downgrades to
"not armed" with a machine-readable ``reason`` — the FIRE is never failed by
a watch.

THIS MODULE IS A CALL-SITE HELPER: no loop, no interval, no thread, no
``start()``, nothing scheduled (D8).
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import threading
import uuid
from dataclasses import dataclass
from typing import Any

# The terminal-event set this lane subscribes to. Imported from the canonical
# home (``watcher_models``) and re-exported here so the armed row carries
# EXACTLY the terminal states — NOT the ``job_create`` default
# (``ALL_WATCHABLE_EVENTS`` also carries ``in_progress`` + the four mid-flight
# QA events).
from daemon.repositories.job_queue.watcher_models import ALL_TERMINAL_STATES

logger = logging.getLogger(__name__)

__all__ = [
    "SYSTEM_WATCH_CAP",
    "FireWatchArming",
    "arm_creator_watch",
    "repoint_creator_watch",
    "settle_creator_watch",
]


# SYSTEM_WATCH_CAP mirrors ``daemon/tools/job_queue.py:116``
# ``MAX_WATCHES_PER_INSTANCE`` (= 50) — the ceiling every watch-family tool
# enforces. It is DECLARED here rather than imported: importing
# ``daemon.tools.job_queue`` at module scope drags the whole tool registry in
# and risks an import cycle (the tools layer imports the services layer). A
# pin test asserts the two values are equal so they cannot drift.
SYSTEM_WATCH_CAP: int = 50

# Lock-guarded per-reason counters. Observability must never break the fire,
# so every bump is guarded and every failure is swallowed.
_COUNTER_LOCK = threading.Lock()
_COUNTERS: dict[str, int] = {}


@dataclass(frozen=True)
class FireWatchArming:
    """The outcome of one arming decision (one schedule fire).

    Attributes:
        armed: True iff a ``job_watchers`` row was written.
        job_id: The pre-generated work id to hand to the fire's enqueue as
            ``work_id`` — ``None`` when nothing was armed.
        creator_instance_id: The creator the watch was armed for — ``None``
            when the schedule carries no creator.
        reason: Machine-readable reason. ``"armed"`` on success; otherwise
            one of ``no_creator`` / ``creator_is_recipient`` /
            ``no_watcher_repo`` / ``watch_cap_reached`` / ``exception:<Type>``.
    """

    armed: bool
    job_id: str | None
    creator_instance_id: str | None
    reason: str


def _bump(reason: str) -> int:
    """Bump the lock-guarded counter for ``reason``. Never raises."""
    try:
        with _COUNTER_LOCK:
            total = _COUNTERS.get(reason, 0) + 1
            _COUNTERS[reason] = total
            return total
    except Exception:  # pragma: no cover — observability must never fail a fire
        return 0


def _counter_snapshot() -> dict[str, int]:
    """A copy of the per-reason counters (private observability read)."""
    try:
        with _COUNTER_LOCK:
            return dict(_COUNTERS)
    except Exception:  # pragma: no cover
        return {}


def _resolve_creator(schedule_config: Any) -> str | None:
    """Read the creator instance id out of the schedule's config mapping.

    The creator is read from the SOURCE CONFIG key ``creator_instance_id``
    — the same key the notice lane reads (``schedule_fire_notify``) — so a
    schedule that cannot produce a notice cannot produce a watch. A config
    that is not a mapping, an absent key, a ``None`` value, or an empty
    string all mean "no creator".
    """
    if not isinstance(schedule_config, dict):
        return None
    raw = schedule_config.get("creator_instance_id")
    if raw is None:
        return None
    creator = str(raw).strip()
    return creator or None


def _is_same_instance(left: str | None, right: Any) -> bool:
    """Identity comparison used by the D2 gate.

    A ``None`` recipient is NOT a match (the identity of the recipient is
    unknown, not equal) — the same reading the notice lane applies.
    """
    if left is None or right is None:
        return False
    return left == str(right).strip()


async def _call_repo(fn: Any, *args: Any) -> Any:
    """Call a repository method OFF the event loop.

    The repository API is synchronous (``count_watches_for_instance`` /
    ``add_watch`` / ``remove_watch``), so the call rides ``asyncio.to_thread``
    — a DB write must not block the fire's event loop. A coroutine-returning
    callable (a coroutine-function double) is awaited here so the write is
    never silently dropped.
    """
    result = await asyncio.to_thread(fn, *args)
    if inspect.isawaitable(result):
        result = await result
    return result


async def arm_creator_watch(
    manager: Any,
    *,
    schedule_config: Any,
    recipient_instance_id: str | None,
) -> FireWatchArming:
    """Arm ONE watch row for the schedule's creator. NEVER raises.

    The decision order is fixed:

    1. resolve the creator from ``schedule_config["creator_instance_id"]`` —
       absent/empty ⇒ ``no_creator`` and NOTHING is armed (D1);
    2. IDENTITY GATE: ``creator == recipient`` ⇒ ``creator_is_recipient`` and
       NOTHING is armed (D2 — the creator is the actor; the fire IS the
       creator's own turn);
    3. no watcher repository on the manager ⇒ ``no_watcher_repo`` (fail-open);
    4. the creator is already at ``SYSTEM_WATCH_CAP`` watches ⇒
       ``watch_cap_reached`` (WARNING + counter; the FIRE is unaffected);
    5. otherwise mint a fresh uuid4 and write the row with the TERMINAL
       event set ⇒ ``armed``.

    Any unexpected exception downgrades to ``armed=False`` with
    ``reason="exception:<Type>"`` — the watch lane never fails a fire.

    Args:
        manager: The instance manager (owns ``_watcher_repo``).
        schedule_config: The schedule's config mapping (source of the
            creator key).
        recipient_instance_id: The instance the fire dispatches into.

    Returns:
        The :class:`FireWatchArming` describing the decision.
    """
    creator: str | None = None
    try:
        # 1 — creator resolution (D1).
        creator = _resolve_creator(schedule_config)
        if not creator:
            _bump("no_creator")
            logger.debug(
                "schedule_fire_watch: schedule carries no creator -> nothing armed"
            )
            return FireWatchArming(
                armed=False,
                job_id=None,
                creator_instance_id=None,
                reason="no_creator",
            )

        # 2 — identity gate (D2).
        if _is_same_instance(creator, recipient_instance_id):
            _bump("creator_is_recipient")
            logger.debug(
                "schedule_fire_watch: creator %s IS the recipient -> nothing armed",
                creator[:8],
            )
            return FireWatchArming(
                armed=False,
                job_id=None,
                creator_instance_id=creator,
                reason="creator_is_recipient",
            )

        # 3 — the watcher repository (fail-open).
        watcher_repo = getattr(manager, "_watcher_repo", None)
        if watcher_repo is None:
            _bump("no_watcher_repo")
            logger.warning(
                "schedule_fire_watch: manager has no _watcher_repo -> nothing "
                "armed for creator %s (the fire is unaffected)",
                creator[:8],
            )
            return FireWatchArming(
                armed=False,
                job_id=None,
                creator_instance_id=creator,
                reason="no_watcher_repo",
            )

        # 4 — the soft cap (skip + WARNING + counter, never a fire failure).
        count = await _call_repo(watcher_repo.count_watches_for_instance, creator)
        if count >= SYSTEM_WATCH_CAP:
            total = _bump("watch_cap_reached")
            logger.warning(
                "schedule_fire_watch: watch cap reached for creator %s "
                "(%s >= %s) -> not armed (skipped_total=%s); the fire is "
                "UNAFFECTED",
                creator[:8],
                count,
                SYSTEM_WATCH_CAP,
                total,
            )
            return FireWatchArming(
                armed=False,
                job_id=None,
                creator_instance_id=creator,
                reason="watch_cap_reached",
            )

        # 4b — B29 (chat-bound instance lifecycle): a superseded CREATOR gets
        # NO new watch row. The fence is consulted BETWEEN the cap check and
        # add_watch; purely additive for non-superseded creators (the fire is
        # never failed by arming). A read error fails open — the G1 fence
        # still refuses the eventual delivery.
        engine = getattr(manager, "engine", None)
        if engine is not None:
            _superseded_creator = False
            try:
                from daemon.services.supersession import (
                    predecessor_is_fenced,
                )

                _superseded_creator = await asyncio.to_thread(
                    predecessor_is_fenced, creator, engine=engine
                )
            except Exception:  # noqa: BLE001 — fail open
                _superseded_creator = False
            if _superseded_creator:
                _bump("superseded_creator")
                logger.info(
                    "schedule_fire_watch: creator %s is superseded -> not "
                    "armed (the fire is unaffected)",
                    creator[:8],
                )
                return FireWatchArming(
                    armed=False,
                    job_id=None,
                    creator_instance_id=creator,
                    reason="superseded_creator",
                )

        # 5 — the arm (terminal events only).
        job_id = str(uuid.uuid4())
        await _call_repo(
            watcher_repo.add_watch, job_id, creator, list(ALL_TERMINAL_STATES)
        )
        _bump("armed")
        logger.info(
            "schedule_fire_watch: armed watch job=%s creator=%s events=%s",
            job_id[:8],
            creator[:8],
            list(ALL_TERMINAL_STATES),
        )
        return FireWatchArming(
            armed=True,
            job_id=job_id,
            creator_instance_id=creator,
            reason="armed",
        )
    except Exception as exc:  # noqa: BLE001 — the fire must never fail on a watch
        reason = f"exception:{type(exc).__name__}"
        _bump(reason)
        logger.warning(
            "schedule_fire_watch: arming failed (%s) for creator %s: %s",
            reason,
            (creator or "-")[:8],
            exc,
        )
        return FireWatchArming(
            armed=False,
            job_id=None,
            creator_instance_id=creator,
            reason=reason,
        )


async def repoint_creator_watch(
    manager: Any,
    *,
    creator_instance_id: str | None,
    stale_job_id: str | None,
    authoritative_job_id: str | None,
) -> bool:
    """Re-point the creator's watch after a DEDUP hit. NEVER raises.

    On an idempotency-key dedup hit the substrate may return a DIFFERENT
    authoritative job id than the one the caller pre-generated
    (``daemon/services/instance_messaging.py`` — the dedup compensation path).
    A watch armed on the local id is then a zombie: this moves the
    subscription onto the authoritative id and removes the stale row — the
    same repair ``job_create`` performs.

    Idempotent: the write is an UPSERT on ``(job_id, instance_id)`` and the
    stale row removal is idempotent, so a repeated call leaves the same end
    state.

    Args:
        manager: The instance manager (owns ``_watcher_repo``).
        creator_instance_id: The creator the watch belongs to.
        stale_job_id: The pre-generated (now stale) work id.
        authoritative_job_id: The work id the substrate actually used.

    Returns:
        True when the re-point was performed, False otherwise (nothing to
        re-point, no watcher repository, or a failure — the fire is never
        failed by a watch).
    """
    creator: str | None = None
    try:
        creator = (
            str(creator_instance_id).strip()
            if creator_instance_id is not None
            else None
        )
        authoritative = (
            str(authoritative_job_id).strip()
            if authoritative_job_id is not None
            else None
        )
        stale = str(stale_job_id).strip() if stale_job_id is not None else None

        if not creator or not authoritative:
            _bump("repoint_incomplete")
            logger.warning(
                "schedule_fire_watch: re-point skipped (creator=%s stale=%s "
                "authoritative=%s)",
                (creator or "-")[:8],
                (stale or "-")[:8],
                (authoritative or "-")[:8],
            )
            return False
        if stale == authoritative:
            # Nothing to move — the arm and the substrate agree.
            _bump("repoint_noop")
            return False

        watcher_repo = getattr(manager, "_watcher_repo", None)
        if watcher_repo is None:
            _bump("repoint_no_watcher_repo")
            logger.warning(
                "schedule_fire_watch: re-point skipped — manager has no "
                "_watcher_repo (creator %s)",
                creator[:8],
            )
            return False

        await _call_repo(
            watcher_repo.add_watch, authoritative, creator, list(ALL_TERMINAL_STATES)
        )
        if stale:
            try:
                await _call_repo(watcher_repo.remove_watch, stale, creator)
            except Exception as exc:  # noqa: BLE001 — best-effort cleanup
                _bump("repoint_stale_remove_failed")
                logger.warning(
                    "schedule_fire_watch: stale watch row %s could not be "
                    "removed for creator %s (best-effort; the stale row is "
                    "harmless): %s",
                    stale[:8],
                    creator[:8],
                    exc,
                )
        _bump("repointed")
        logger.info(
            "schedule_fire_watch: re-pointed watch %s -> %s for creator %s",
            (stale or "-")[:8],
            authoritative[:8],
            creator[:8],
        )
        return True
    except Exception as exc:  # noqa: BLE001 — the fire must never fail on a watch
        reason = f"repoint_exception:{type(exc).__name__}"
        _bump(reason)
        logger.warning(
            "schedule_fire_watch: re-point failed (%s) for creator %s: %s",
            reason,
            (creator or "-")[:8],
            exc,
        )
        return False


async def settle_creator_watch(
    manager: Any,
    *,
    arming: FireWatchArming | None,
    enqueue_result: Any,
) -> str:
    """Settle the creator's watch against the substrate's enqueue answer.

    The ONE post-enqueue repair BOTH scheduler lanes (direct
    ``_route_via_job_queue`` AND deferred ``_defer_delivery``) run — they
    cannot drift. The verdict is decided on the substrate's REPORTED dedup
    arm (``AsyncMessageResult.dedup_arm``, F1 leader adjudication
    2026-12-01 @ 06ea33c33), never on ``queued`` (a dispatch-confirmation
    axis, never a dedup signal):

    * ``"noop"``      — nothing was armed: there is no row and nothing to
      repair.
    * ``"repointed"`` — ``dedup_arm == "genuine"`` (or the legacy shape:
      the returned job id differs from the armed id). The armed id is a
      zombie on a dedup hit; the watch is RE-POINTED onto the AUTHORITATIVE
      id via :func:`repoint_creator_watch` (POK job-lookup-01: key
      follow-ups on the authoritative id, never the caller's).
    * ``"dropped"``   — ``dedup_arm == "masquerade"``. The returned row was
      a phantom fallback re-insert carrying OUR mint; the compensation has
      already cancelled it, and a watch left keyed on that SAME id would
      revive the creator for a fire that never happened (a spurious
      ``[JOB_EVENT] cancelled``). The armed row is REMOVED. The drop keys
      on the ARM — NOT on ``dedup_job_cancelled`` (an uncancellable
      fallback row is still a phantom).
    * ``"kept"``      — the armed id IS the live delivery (no dedup, or the
      DEFERRED lane's deliberate terminal-bypass where ``dedup_arm`` is
      None, DEC-18): the row stays.

    The two arm verdicts are disjoint BY CONSTRUCTION: on the masquerade
    arm the compensation rebinds the result's ``job_id`` onto the caller's
    own mint (``_comp["job_id"] == local_job_id == the armed id``), so a
    masquerade never takes the ids-differ leg.

    NEVER raises: every step is guarded and a per-verdict counter is
    bumped (``settle_noop`` / ``settle_kept`` / ``settle_repointed`` /
    ``settle_dropped`` plus the failure reasons). A settle defect must
    never flip a fire to FAILED.

    Args:
        manager: The instance manager (owns ``_watcher_repo``).
        arming: The :class:`FireWatchArming` the lane armed with (or
            ``None`` / a not-armed outcome).
        enqueue_result: The substrate's ``AsyncMessageResult`` (or any
            attribute-compatible double).

    Returns:
        Exactly one of ``"noop"`` | ``"kept"`` | ``"repointed"`` |
        ``"dropped"``. On an internal failure the call downgrades to
        ``"kept"`` (the armed row is left in place — a stale-but-harmless
        row beats a mis-drop) and the failure is counted + logged.
    """
    creator: str | None = None
    try:
        if (
            arming is None
            or not getattr(arming, "armed", False)
            or not getattr(arming, "job_id", None)
        ):
            _bump("settle_noop")
            return "noop"

        raw_creator = getattr(arming, "creator_instance_id", None)
        creator = str(raw_creator).strip() if raw_creator is not None else None
        armed_id = str(arming.job_id).strip()
        raw_result_job_id = getattr(enqueue_result, "job_id", None)
        result_job_id = (
            str(raw_result_job_id).strip()
            if raw_result_job_id is not None
            else None
        )
        dedup_arm = getattr(enqueue_result, "dedup_arm", None)

        # The repoint leg FIRST (the brief's verdict order): a masquerade
        # hit carries result.job_id == the armed id (disjointness — see the
        # docstring), so it can never take this leg; a genuine dedup or a
        # bare ids-differ always means the armed id is a zombie.
        if dedup_arm == "genuine" or result_job_id != armed_id:
            await repoint_creator_watch(
                manager,
                creator_instance_id=creator,
                stale_job_id=armed_id,
                authoritative_job_id=result_job_id,
            )
            _bump("settle_repointed")
            return "repointed"

        if dedup_arm == "masquerade":
            watcher_repo = getattr(manager, "_watcher_repo", None)
            if watcher_repo is None:
                # Fail-open: no repository ⇒ no row to remove (the verdict
                # still describes the settle decision).
                _bump("drop_no_watcher_repo")
                logger.warning(
                    "schedule_fire_watch: masquerade drop skipped — manager "
                    "has no _watcher_repo (armed id %s)",
                    armed_id[:8],
                )
            else:
                try:
                    await _call_repo(watcher_repo.remove_watch, armed_id, creator)
                    _bump("settle_dropped")
                    logger.info(
                        "schedule_fire_watch: masquerade — dropped the "
                        "creator's watch on the cancelled phantom fallback "
                        "(armed id %s, creator %s)",
                        armed_id[:8],
                        (creator or "-")[:8],
                    )
                except Exception as drop_exc:  # noqa: BLE001 — best-effort
                    _bump("drop_failed")
                    logger.warning(
                        "schedule_fire_watch: masquerade drop failed for "
                        "armed id %s (best-effort; the row is harmless — "
                        "its job is terminal): %s",
                        armed_id[:8],
                        drop_exc,
                    )
            return "dropped"

        _bump("settle_kept")
        return "kept"
    except Exception as exc:  # noqa: BLE001 — the fire must never fail on a watch
        reason = f"settle_exception:{type(exc).__name__}"
        _bump(reason)
        logger.warning(
            "schedule_fire_watch: settle failed (%s) for creator %s: %s",
            reason,
            (creator or "-")[:8],
            exc,
        )
        return "kept"
