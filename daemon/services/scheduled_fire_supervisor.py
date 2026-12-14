"""Scheduled-fire supervisor (fix/post-outage-recovery SCOPE b3, Addendum A.4).

The execution receipt makes the repair path DECIDABLE. This always-on service
consumes it: a fire whose receipt says ``never-started`` / ``failed-to-dispatch``
(or a ``dispatched`` row stale past a deadline) is re-driven — a lost scheduled
turn is never silently left as ``queued`` with nothing to consume.

Design (house pattern: interval-driven, first tick IMMEDIATE, fail-loud)
-----------------------------------------------------------------------
* **Selection is 100% DB-derived** — one indexed query over
  ``schedule_executions`` (``select_supervisor_candidates``), bounded by a
  ``triggered_at`` lookback so legacy rows (which predate the receipt
  contract) are NEVER re-driven en masse.
* **Re-drive is an ACTION, not a status** — the CAS stamp
  (``claim_execution_redrive``) advances ONLY the re-drive COUNT
  (``redriven_at`` + ``redrive_count``); the actual re-drive goes through
  the F2 make-claimable + wake path via the injected callback. The row's
  status moves to ``dispatched`` ONLY AFTER a successful re-drive (and
  only with a non-NULL instance handle — A.1: ``dispatched`` means a turn
  started). There is NO direct claim: ``claim_pending_task``'s
  pending→running UPDATE stays the single consumer CAS (at-most-one turn).
* **Observation-safe** — a task already RUNNING on the instance at the
  deadline is a slow start, NEVER double-driven (``find_running_by_instance``).
* **Dead-lineage-safe** — a terminal instance is terminalized as
  ``failed-to-dispatch`` with a LOUD reason; no resurrection.
* **Bounded** — re-drives per execution are capped (default 2); a row that
  went stale AGAIN after its re-drive surfaces LOUDLY and then terminalizes
  instead of looping forever.
* **Never-wedge** — three-layer isolation (per-candidate → sweep → loop)
  with the structured ``[SCHEDULED_SUPERVISOR_*]`` ERROR markers (the
  reconciler's N4-corrected marker discipline: distinct markers per failure
  class, never a mislabeled "DB error" for a CAS/refusal loss).

Kill-switch
-----------
``ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR=0`` disables the lane (default ON).
Precedent: ``ENSEMBLE_AUTO_CONTINUE_RUNNING_ON_RESTART`` /
``ENSEMBLE_HARD_REBOOT_BOOT_PASS`` (both default ON, ``=0`` disables). The
interval and deadline/lookback/cap knobs are read per-sweep from the
environment with defensive coercion (same shape as MissionStrandHealer).
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from daemon.repositories.source.repository import (
    DeliveryVerdict,
    LineageVerdict,
    redrive_attempt_budget,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from daemon.manager import InstanceManager

# ── Kill-switch + knob defaults ────────────────────────────────────────────
KILL_SWITCH_ENV = "ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR"
INTERVAL_ENV = "ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR_INTERVAL_SECONDS"
DEADLINE_ENV = "ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR_STALE_DEADLINE_SECONDS"
LOOKBACK_ENV = "ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR_LOOKBACK_HOURS"
MAX_REDRIVES_ENV = "ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR_MAX_REDRIVES"

DEFAULT_INTERVAL_SECONDS = 300
DEFAULT_STALE_DEADLINE_SECONDS = 180       # A.4 default, range [120, 300]
MIN_STALE_DEADLINE_SECONDS = 120
MAX_STALE_DEADLINE_SECONDS = 300
DEFAULT_LOOKBACK_HOURS = 24                # legacy rows never flood the lane
DEFAULT_MAX_REDRIVES = 2
DEFAULT_BATCH_LIMIT = 200

#: GENUINELY dead instance states — a re-drive against one is wasted work.
#: 'completed' is DELIBERATELY ABSENT: it is the REUSABLE between-turns status
#: (instance/models.py:26), so an instance sitting at 'completed' says NOTHING
#: about whether its fire delivered. Its presence here is what terminalized a
#: legitimate 63-minute fire as 'failed-to-dispatch'.
#: This leg is a RE-DRIVE VETO, reached only after the lineage says
#: NO_DELIVERY — it can never override a delivery that exists.
_DEAD_INSTANCE_STATUSES = ("terminated", "error", "failed")

#: The TRUTHFUL re-drive outcomes (the injected callback's ``status``).
#: Everything else is a REFUSAL: the row keeps its prior truthful status,
#: the re-drive is re-armed, and the cap bounds it.
#:
#: * ``pending_redrive``  — the F2 make-claimable + wake found the durable
#:   task and made it claimable (the turn starts).
#: * ``redriven``         — the adapter re-dispatched the fire (the
#:   instance-less leg) — a turn started.
#: * ``dispatched``       — the re-drive reported a durable dispatch.
#: * ``resuming``         — the paused-resume leg scheduled a graph resume.
#: * ``already_resuming`` — a resume is ALREADY in flight (the work IS
#:   covered — never a refusal).
#: * ``wake_enqueued``    — the WAITING_CHILDREN wake leg enqueued a turn.
_REDRIVE_ACCEPTED_STATUSES = frozenset(
    {
        "pending_redrive",
        "redriven",
        "dispatched",
        "resuming",
        "already_resuming",
        "wake_enqueued",
    }
)

#: The prior-status classes the supervisor distinguishes. ``dispatched`` and
#: ``triggered`` are the STALE class (today's open states — the fire's
#: receipt is open); ``never-started`` / ``failed-to-dispatch`` are the
#: never-began class.
_STALE_OPEN_STATUSES = frozenset({"dispatched", "triggered"})


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        logger.warning(
            "[SCHEDULED_SUPERVISOR] non-numeric %s=%r — using default %d",
            name, raw, default,
        )
        return default


def kill_switch_enabled() -> bool:
    """Default ON; ``=0`` (or false/no/off) disables."""
    raw = os.environ.get(KILL_SWITCH_ENV)
    if raw is None:
        return True
    return raw.strip().lower() not in ("0", "false", "no", "off")


def _caller_cancel_requested() -> bool:
    """True iff the CURRENT task itself has a pending cancel request.

    House pattern: ``daemon/mcp/stdio_wrapper.py::_is_caller_cancelled``
    (and ``daemon/mcp/managed_session.py``'s cancel-scope guard) —
    ``asyncio.CancelledError`` is a ``BaseException`` since 3.8, so a
    cancel raised INSIDE a nested await (an inner future cancelled by
    another party) escapes every ``except Exception`` net. The
    discriminator lets a periodic sweep tell the two apart:

    * ``cancelling() > 0`` — THIS task was cancelled (shutdown) ⇒ the
      CancelledError must PROPAGATE (never swallow a shutdown);
    * ``cancelling() == 0`` — an inner cancellation escaped ⇒ the sweep
      continues (one candidate's cancel never aborts the sweep).

    NIT-3 (fix/post-outage-recovery b4).
    """
    task = None
    try:
        task = asyncio.current_task()
    except RuntimeError:  # pragma: no cover — no running loop (a plain thread)
        return False
    if task is None:
        return False
    try:
        return task.cancelling() > 0
    except AttributeError:  # pragma: no cover — pre-3.11 fallback
        return bool(getattr(task, "_must_cancel", False))


@dataclass
class SupervisorResult:
    """Per-sweep totals. Every counter zero-initialized for clean fast paths."""

    candidates: int = 0
    #: never-started / failed-to-dispatch fires re-driven.
    redriven: int = 0
    #: dispatched-stale fires whose pending task was found + woken.
    recovered: int = 0
    #: slow start — task RUNNING at the deadline, NOT re-driven.
    skipped_processing: int = 0
    #: dead lineage — terminalized failed-to-dispatch loudly.
    terminal_dead_lineage: int = 0
    #: re-drive cap exhausted — terminalized loudly, no loop.
    terminal_cap: int = 0
    #: CAS lost (row gone / already stamped this tick / terminal).
    skipped_cas_lost: int = 0
    #: The claim's ``lineage-exists`` sentinel — durable delivery evidence
    #: exists for this execution, so the CAS refused the re-drive. Its own
    #: counter + marker (never folded into the generic CAS-lost class).
    skipped_lineage_exists: int = 0
    #: callback refused / found no work — surfaced, re-armed next tick.
    skipped_redrive_refused: int = 0
    #: NIT-3 — an INNER CancelledError escaped a candidate's re-drive.
    #: Logged LOUD (never swallowed silently), the candidate is skipped,
    #: and the sweep CONTINUES. An outer cancel (shutdown) propagates.
    skipped_redrive_cancelled: int = 0
    #: NIT-1 — the instance-less leg found LIVE delivery evidence and
    #: refused to double-drive it.
    skipped_delivery_in_flight: int = 0
    #: NIT-1 — the instance-less leg found a LANDED delivery (a done
    #: JobItem terminalized 'completed') and healed the receipt to
    #: ``executed`` instead of re-dispatching a SECOND delivery. The
    #: counter advances ONLY on a REAL heal (the seam's rowcount == 1).
    healed_receipt: int = 0
    #: The heal's row VANISHED under it (no write, no row) — its own
    #: disposition (never counted as a heal).
    heal_vanished_row: int = 0
    #: The heal found the receipt ALREADY closed 'executed' (rowcount 0,
    #: no write) — NOT a heal, its own disposition.
    heal_already_closed: int = 0
    #: The heal did not close the receipt (rowcount 0, the row is open —
    #: e.g. the A.1 handle refusal) — NOT a heal, its own disposition.
    heal_not_healed: int = 0
    #: BEGAN — evidence exists, nothing resolved; never a second delivery.
    skipped_delivery_began: int = 0
    #: The lineage read was UNAVAILABLE — the wiring fault (ERROR) or the
    #: raised read (ERROR). Both fail closed, never re-driven.
    skipped_lineage_unavailable: int = 0
    #: An EXPLICIT non-``no_delivery`` verdict (e.g. ``unknown``) — the
    #: exhaustive fail-closed guard skipped it. A BENIGN skip, never an
    #: error, and never re-driven (its own counter).
    skipped_lineage_verdict_not_no_delivery: int = 0
    #: The supervisor already terminalized this row (sticky-forever).
    skipped_supervisor_terminalized: int = 0
    #: The refusal-loop attempt budget is exhausted.
    skipped_attempts_exceeded: int = 0
    skipped_kill_switch: int = 0
    errors: int = 0
    duration_seconds: float = 0.0
    mode: str = "unknown"


class ScheduledFireSupervisor:
    """Always-on re-drive supervisor for scheduled-fire receipts."""

    def __init__(
        self,
        manager: "InstanceManager",
        *,
        source_repo: Any | None = None,
        task_repo: Any | None = None,
        instance_repo: Any | None = None,
        redrive_callback: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]] | None = None,
        interval_seconds: int | None = None,
    ) -> None:
        self._manager = manager
        self._source_repo = source_repo if source_repo is not None else getattr(manager, "_source_repository", None)
        self._task_repo = task_repo if task_repo is not None else getattr(manager, "_task_repo", None)
        self._instance_repo = instance_repo if instance_repo is not None else getattr(manager, "_instance_repository", None)
        self._redrive_callback = redrive_callback
        self._interval_seconds = interval_seconds if interval_seconds is not None else DEFAULT_INTERVAL_SECONDS
        self._task: asyncio.Task | None = None
        self._stopping = False

    # ── Lifecycle (mirrors WatchReconcileSweepService) ─────────────────────

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stopping = False
            self._task = asyncio.create_task(self._run(), name="scheduled-fire-supervisor")

    async def stop(self) -> None:
        self._stopping = True
        task = self._task
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _run(self) -> None:
        # First tick IMMEDIATE (house fast-on-boot catch-up), then interval.
        while not self._stopping:
            try:
                await self.sweep_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — loop-level isolation
                logger.error(
                    "[SCHEDULED_SUPERVISOR_LOOP_ERROR] %s: %s",
                    type(exc).__name__, exc,
                )
            try:
                await asyncio.sleep(self._interval_seconds)
            except asyncio.CancelledError:
                break

    # ── Helpers ────────────────────────────────────────────────────────────

    @staticmethod
    def _log_db_error(pass_name: str, result: SupervisorResult, exc: BaseException, **ctx: Any) -> None:
        detail = " ".join(f"{k}={v}" for k, v in ctx.items())
        logger.error(
            "[SCHEDULED_SUPERVISOR_DB_ERROR] pass=%s errors=%d %s: %s: %s",
            pass_name, result.errors, detail, type(exc).__name__, exc,
        )

    @staticmethod
    def _log_cas_error(pass_name: str, result: SupervisorResult, exc: BaseException, **ctx: Any) -> None:
        """The CAS-leg marker — SPLIT from the DB marker.

        A failed CAS arm is NOT a database failure: the arm can raise for
        a signature/logic reason (a mis-bound call site) as well as for a
        DB reason. Labelling every claim failure ``[..._DB_ERROR]``
        mislabels the CAS class — the exact blindness the reconciler's
        N4-corrected marker discipline forbids (distinct markers per
        failure class).
        """
        detail = " ".join(f"{k}={v}" for k, v in ctx.items())
        logger.error(
            "[SCHEDULED_SUPERVISOR_CAS_ERROR] pass=%s errors=%d %s: %s: %s",
            pass_name, result.errors, detail, type(exc).__name__, exc,
        )

    def _record_terminalization(
        self,
        marker: str,
        counter: str,
        rowcount: int,
        prior_status: Any,
        execution_id: Any,
        detail: Any,
        result: SupervisorResult,
    ) -> None:
        """§2.5's first-vs-repeat log demotion, driven by the write's rowcount.

        A write happened ⇔ rowcount == 1. A REPEAT ⇔ the candidate's prior
        status was already 'failed-to-dispatch'. A refused write (rowcount 0)
        is INFO and counts nothing. A raised write is ERROR and counts nothing
        (handled by the caller's ``_log_db_error``).

        W5 — COUNTING: a REPEAT write is NOT counted again. The repository's
        ``terminalize_execution_redrive_failed`` admits 'failed-to-dispatch'
        in its WHERE, so re-terminalizing an already-terminalized row still
        returns ``rowcount == 1`` — the rowcount alone cannot tell a FIRST
        write from a REPEAT. The counter therefore advances ONLY on a first
        write (``prior_status != 'failed-to-dispatch'``); a repeat is logged
        at INFO (the §2.5 demotion) and counts NOTHING, so one terminalization
        event is counted exactly once.
        """
        if rowcount != 1:
            logger.info(
                "[SCHEDULED_SUPERVISOR_%s_TERMINALIZE_NOOP] execution=%s — "
                "the row was already terminal; no write, no count",
                marker, str(execution_id)[:8],
            )
            return
        is_repeat = str(prior_status) == "failed-to-dispatch"
        if not is_repeat:
            setattr(result, counter, getattr(result, counter) + 1)
        level = logging.INFO if is_repeat else logging.WARNING
        logger.log(
            level,
            "[SCHEDULED_SUPERVISOR_%s] execution=%s %s — terminalized "
            "failed-to-dispatch (%s), NO resurrection",
            marker, str(execution_id)[:8], detail,
            "repeat" if is_repeat else "first write",
        )

    def _instance_status(self, instance_id: str) -> str | None:
        """Best-effort live instance status (None = unresolvable)."""
        if self._instance_repo is None:
            return None
        try:
            row = self._instance_repo.get(instance_id)
        except Exception:  # noqa: BLE001
            return None
        return getattr(row, "status", None) if row is not None else None

    def _instance_is_superseded(self, instance_id: str) -> bool:
        """B24 — TRUE iff the instance carries a supersession record.

        A read error FAILS OPEN (the F2 liveness gate + G1/G3 remain the
        authoritative fences). A fenced row is dead lineage for the
        re-drive even when its status is RUNNING (the crash window).
        """
        from daemon.services.supersession import predecessor_is_fenced

        return predecessor_is_fenced(
            instance_id, engine=getattr(self._instance_repo, "engine", None)
        )

    def _task_is_processing(self, instance_id: str) -> bool:
        """True iff a RUNNING task exists (slow start — never double-drive)."""
        if self._task_repo is None:
            return False
        try:
            return self._task_repo.find_running_by_instance(instance_id) is not None
        except Exception:  # noqa: BLE001 — unresolvable ⇒ not a blocker
            return False

    async def _redrive(self, candidate: dict[str, Any]) -> dict[str, Any]:
        """Invoke the injected re-drive action (F2 make-claimable + wake)."""
        if self._redrive_callback is None:
            return {"status": "no_callback"}
        return await self._redrive_callback(candidate)

    async def _heal_landed_receipt(
        self,
        execution_id: str,
        outcome: str,
        evidence_rows: list[dict[str, Any]],
        result: SupervisorResult,
    ) -> bool:
        """Close a receipt whose delivery LANDED but whose dispatched
        write was LOST (NIT-1 / v5 LANDED + DEAD).

        ``outcome`` rides the house's CLOSED two-value vocabulary
        ('completed' | 'error'). A genuinely failed delivery is healed to
        ``executed`` + ``error`` — NEVER 'failed-to-dispatch'. The instance
        handle rides along from the verdict's evidence when available.

        A refused heal (A.1: no instance handle) leaves the row OPEN, and
        the candidate is STILL never re-driven here — the delivery DID land.

        THE ROWCOUNT IS THE TRUTH (M1): the seam returns ``(row, rowcount)``
        and the disposition is decided on the TUPLE, never on the row's
        status alone:

        * ``rowcount == 1`` → a REAL heal (the counter AND the
          ``_LANDED_DELIVERY_HEALED`` marker advance);
        * ``row is None`` → the row VANISHED under the heal (no write, no
          row) — its own INFO disposition, never a heal;
        * ``rowcount == 0`` and the row is already ``executed`` → the
          receipt was ALREADY closed — its own INFO disposition, never a
          heal (inferring "healed" from the status alone over-counts a
          heal that never happened);
        * ``rowcount == 0`` and the row is open → the heal did NOT close
          it (the A.1 handle refusal) — its own INFO disposition, never a
          heal.
        """
        healer = getattr(
            self._source_repo, "heal_execution_receipt_executed", None
        )
        if healer is None:
            return False
        instance_id = next(
            (
                row.get("instance_id")
                for row in evidence_rows
                if row.get("instance_id")
            ),
            None,
        )
        try:
            healed, rowcount = await asyncio.to_thread(
                healer, execution_id, outcome, instance_id,
            )
        except Exception as exc:  # noqa: BLE001 — fail-soft, re-armed
            result.errors += 1
            self._log_db_error("receipt_heal", result, exc)
            return False
        if rowcount == 1:
            result.healed_receipt += 1
            # §2.5: a heal SUCCESS is an expected disposition, not a fault.
            logger.info(
                "[SCHEDULED_SUPERVISOR_LANDED_DELIVERY_HEALED] execution=%s "
                "instance=%s outcome=%s — the delivery LANDED but the "
                "dispatched-receipt write was lost; the receipt is healed to "
                "``executed`` and NO second delivery is minted",
                str(execution_id)[:8],
                str(instance_id or "")[:8], outcome,
            )
            return True
        if healed is None:
            result.heal_vanished_row += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_HEAL_ROW_VANISHED] execution=%s — the "
                "receipt row vanished under the landed-delivery heal (no "
                "write, no row to close); the candidate is skipped and NOT "
                "counted as a heal",
                str(execution_id)[:8],
            )
            return False
        status = getattr(healed, "status", None)
        if status == "executed":
            result.heal_already_closed += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_HEAL_ALREADY_CLOSED] execution=%s — "
                "the receipt was ALREADY closed 'executed' (the heal wrote "
                "nothing); NOT counted as a heal",
                str(execution_id)[:8],
            )
            return True
        result.heal_not_healed += 1
        # WARNING (NOT INFO): this is the A.1 NULL-handle REFUSAL — the row
        # keeps its OPEN state. The pre-change code logged it at WARNING
        # (``_SCHEDULED_SUPERVISOR_HEAL_REFUSED``) and the M1 split must NOT
        # demote the one diagnostic that says "the receipt is still open".
        logger.warning(
            "[SCHEDULED_SUPERVISOR_HEAL_NOT_HEALED] execution=%s status=%s — "
            "the landed-delivery heal did NOT close the receipt (no "
            "non-NULL instance handle; A.1 forbids a completed fire with a "
            "NULL handle); the row keeps its open state and is NOT counted "
            "as a heal",
            str(execution_id)[:8], status,
        )
        return True

    async def _resolve_verdict(
        self,
        candidate: dict[str, Any],
        lookback_cutoff: str | None,
        result: SupervisorResult,
    ) -> DeliveryVerdict | None:
        """The fail-closed three-source probe. ``None`` ⇒ skip the candidate."""
        resolver = getattr(self._source_repo, "resolve_execution_delivery", None)
        if resolver is None:
            # A WIRING FAULT is a genuine ERROR — its own marker (the
            # marker discipline: distinct markers per failure class).
            result.errors += 1
            result.skipped_lineage_unavailable += 1
            logger.error(
                "[SCHEDULED_SUPERVISOR_LINEAGE_WIRING_FAULT] execution=%s — "
                "the source repo exposes no resolve_execution_delivery; "
                "the candidate is SKIPPED (fail closed)",
                str(candidate.get("execution_id"))[:8],
            )
            return None
        try:
            return await asyncio.to_thread(
                resolver,
                candidate.get("execution_id"),
                candidate.get("job_item_id"),
                lookback_cutoff=lookback_cutoff,
            )
        except Exception as exc:  # noqa: BLE001 — fail CLOSED
            # A RAISED READ is a genuine ERROR too — its own marker and its
            # own error count (the ERROR classes are exactly two).
            result.errors += 1
            result.skipped_lineage_unavailable += 1
            logger.error(
                "[SCHEDULED_SUPERVISOR_LINEAGE_READ_FAILED] execution=%s — "
                "the delivery-lineage read FAILED (%s: %s); the candidate "
                "is SKIPPED (fail closed: without a lineage verdict a "
                "re-drive is an unguarded second delivery)",
                str(candidate.get("execution_id"))[:8],
                type(exc).__name__, exc,
            )
            return None

    # ── Main sweep ─────────────────────────────────────────────────────────

    async def sweep_once(self) -> SupervisorResult:
        """One bounded re-drive sweep. Never raises out of the caller."""
        result = SupervisorResult()
        if not kill_switch_enabled():
            result.skipped_kill_switch = 1
            result.mode = "off"
            logger.info(
                "[SCHEDULED_SUPERVISOR] OFF: %s=0 — lane skipped", KILL_SWITCH_ENV
            )
            return result
        result.mode = "on"

        if self._source_repo is None:
            result.errors += 1
            self._log_db_error("wiring", result, RuntimeError("source_repo unavailable"))
            return result

        deadline = _env_int(DEADLINE_ENV, DEFAULT_STALE_DEADLINE_SECONDS)
        deadline = max(MIN_STALE_DEADLINE_SECONDS, min(MAX_STALE_DEADLINE_SECONDS, deadline))
        lookback_h = max(1, _env_int(LOOKBACK_ENV, DEFAULT_LOOKBACK_HOURS))
        max_redrives = max(1, _env_int(MAX_REDRIVES_ENV, DEFAULT_MAX_REDRIVES))
        now = datetime.now(timezone.utc)
        stale_before = (now - timedelta(seconds=deadline)).isoformat()
        lookback_cutoff = (now - timedelta(hours=lookback_h)).isoformat()
        tick_stamp = now.isoformat()

        loop_started = time.monotonic()
        try:
            try:
                candidates = await asyncio.to_thread(
                    self._source_repo.select_supervisor_candidates,
                    stale_before, lookback_cutoff, DEFAULT_BATCH_LIMIT,
                )
            except Exception as exc:  # noqa: BLE001 — fail loudly, never raise
                result.errors += 1
                self._log_db_error("selection", result, exc)
                return result
            result.candidates = len(candidates)

            for candidate in candidates:
                try:
                    await self._process_candidate(
                        candidate, tick_stamp, max_redrives, result,
                        lookback_cutoff,
                    )
                except asyncio.CancelledError:
                    # NIT-3: CancelledError is a BaseException — it escapes
                    # the ``except Exception`` below. Distinguish (house
                    # pattern: ``daemon/mcp/managed_session.py`` /
                    # ``stdio_wrapper._is_caller_cancelled``):
                    #   * THIS task was cancelled (shutdown) ⇒ PROPAGATE;
                    #   * an inner cancellation escaped the candidate's
                    #     re-drive ⇒ log LOUD (never swallowed silently),
                    #     count it, and CONTINUE with the remaining
                    #     candidates — one candidate's cancel never
                    #     aborts the sweep.
                    if _caller_cancel_requested():
                        raise
                    result.skipped_redrive_cancelled += 1
                    logger.error(
                        "[SCHEDULED_SUPERVISOR_REDRIVE_CANCELLED] "
                        "execution=%s — a CancelledError escaped the "
                        "candidate's re-drive while this sweep task is NOT "
                        "being cancelled; the candidate is skipped and the "
                        "sweep CONTINUES (the cancel is NOT swallowed "
                        "silently)",
                        str(candidate.get("execution_id"))[:8],
                    )
                except Exception as exc:  # noqa: BLE001 — per-candidate isolation
                    result.errors += 1
                    self._log_db_error(
                        "candidate", result, exc,
                        execution=str(candidate.get("execution_id"))[:8],
                    )
        except Exception as exc:  # noqa: BLE001 — sweep-level isolation
            result.errors += 1
            self._log_db_error("sweep", result, exc)
        finally:
            result.duration_seconds = time.monotonic() - loop_started

        logger.info(
            "[SCHEDULED_SUPERVISOR] summary: candidates=%d redriven=%d "
            "recovered=%d skipped_processing=%d dead_lineage=%d cap_terminal=%d "
            "cas_lost=%d lineage_exists=%d refused=%d cancelled=%d "
            "healed_receipt=%d heal_vanished=%d heal_already_closed=%d "
            "heal_not_healed=%d "
            "skipped_delivery_in_flight=%d skipped_delivery_began=%d "
            "skipped_lineage_unavailable=%d "
            "skipped_lineage_verdict_not_no_delivery=%d "
            "skipped_supervisor_terminalized=%d skipped_attempts_exceeded=%d "
            "errors=%d duration_s=%.3f mode=%s",
            result.candidates, result.redriven, result.recovered,
            result.skipped_processing, result.terminal_dead_lineage,
            result.terminal_cap, result.skipped_cas_lost,
            result.skipped_lineage_exists,
            result.skipped_redrive_refused, result.skipped_redrive_cancelled,
            # W8 — the six non-error dispositions are part of the per-tick
            # summary: a heal or a skip must be OBSERVABLE without reading
            # the per-candidate INFO lines.
            result.healed_receipt,
            result.heal_vanished_row, result.heal_already_closed,
            result.heal_not_healed,
            result.skipped_delivery_in_flight, result.skipped_delivery_began,
            result.skipped_lineage_unavailable,
            result.skipped_lineage_verdict_not_no_delivery,
            result.skipped_supervisor_terminalized, result.skipped_attempts_exceeded,
            result.errors,
            result.duration_seconds, result.mode,
        )
        return result

    async def _process_candidate(
        self,
        candidate: dict[str, Any],
        tick_stamp: str,
        max_redrives: int,
        result: SupervisorResult,
        lookback_cutoff: str | None = None,
    ) -> None:
        execution_id = candidate.get("execution_id")
        instance_id = candidate.get("instance_id")
        status = candidate.get("status")
        if not execution_id:
            return

        # (0) THE LINEAGE VERDICT — runs for EVERY candidate (design §2.1.4).
        #     Liveness is a property of the FIRE'S OWN delivery lineage, never
        #     of the session instance's status: 'completed' is the REUSABLE
        #     between-turns state, so an instance sitting at 'completed' says
        #     NOTHING about whether its fire delivered. The 180 s deadline is
        #     a SELECTION enqueue-grace ONLY — never a verdict timer.
        verdict = await self._resolve_verdict(candidate, lookback_cutoff, result)
        if verdict is None:
            return  # UNKNOWN — fail closed.
        state = getattr(verdict.state, "value", verdict.state)
        fire_began = bool(getattr(verdict, "evidence_nonempty", False))
        evidence_rows = [
            row
            for group in (
                getattr(verdict, "job_items", ()),
                getattr(verdict, "messages", ()),
                getattr(verdict, "tasks", ()),
            )
            for row in group
        ]

        if state == LineageVerdict.LIVE.value:
            result.skipped_delivery_in_flight += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_DELIVERY_IN_FLIGHT] execution=%s — "
                "the lineage shows an in-flight delivery; NOT re-driven, "
                "NOT terminalized (never double-drive a live delivery)",
                str(execution_id)[:8],
            )
            return

        if state in (LineageVerdict.LANDED.value, LineageVerdict.DEAD.value):
            # (i) + (iii): the delivery RESOLVED. Close the receipt to the
            # truth. Return UNCONDITIONALLY, whatever the heal's outcome —
            # a landed delivery is NEVER re-driven.
            await self._heal_landed_receipt(
                execution_id, verdict.outcome or "error", evidence_rows, result,
            )
            return

        if state == LineageVerdict.BEGAN.value:
            # Evidence exists but nothing resolved (canonical shape: MQ
            # terminal + Task/JobItem GC'd). Neither re-drive nor terminalize.
            result.skipped_delivery_began += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_DELIVERY_BEGAN] execution=%s — the "
                "lineage shows the fire BEGAN but has not resolved; neither "
                "re-driven nor terminalized (re-examined next sweep)",
                str(execution_id)[:8],
            )
            return

        # W7 — EXHAUSTIVE fail-closed: the ONLY state that may fall through
        # to the re-drive is an EXPLICIT NO_DELIVERY. Every other state —
        # an explicit UNKNOWN verdict, or a state the vocabulary gains
        # later — is SKIPPED, never re-driven. Before this guard an
        # explicit UNKNOWN verdict fell through to the NO_DELIVERY branch
        # and minted a SECOND delivery for a fire whose fate was unknown.
        if state != LineageVerdict.NO_DELIVERY.value:
            # A BENIGN skip — its own marker + its own counter (never folded
            # into the two ERROR classes, never an error itself).
            result.skipped_lineage_verdict_not_no_delivery += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_LINEAGE_VERDICT_NOT_NO_DELIVERY] "
                "execution=%s — the lineage verdict is '%s' (NOT "
                "no_delivery); the candidate is SKIPPED (fail closed: only "
                "an explicit no_delivery verdict may re-drive)",
                str(execution_id)[:8], state,
            )
            return

        # state == NO_DELIVERY — the recovery intent. Fall through.

        # (0b) THE STICKY RULE (R-C): a row the SUPERVISOR terminalized is
        #      never re-driven again. Checked AFTER the verdict, so a landed
        #      delivery can still be HEALED (the heal seam is marker-UNGATED).
        if candidate.get("supervisor_terminalized_at"):
            result.skipped_supervisor_terminalized += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_ALREADY_TERMINALIZED] execution=%s — "
                "the supervisor already terminalized this row; NOT re-driven "
                "(sticky-forever; the heal seam stays marker-ungated)",
                str(execution_id)[:8],
            )
            return

        # (0c) The refusal-loop bound is dropped in the SERVICE LAYER, before
        #      the claim — the atomic WHERE clause remains the authority.
        #      The bound is read from the repository's PUBLIC helper (the
        #      single source of the multiplier), never re-derived here.
        max_attempts = redrive_attempt_budget(max_redrives)
        if (candidate.get("redrive_attempts") or 0) >= max_attempts:
            result.skipped_attempts_exceeded += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_ATTEMPTS_EXCEEDED] execution=%s — "
                "the refusal-loop attempt budget is exhausted; NOT re-driven",
                str(execution_id)[:8],
            )
            return

        # (1) Observation-safe: a task RUNNING at the deadline is a slow
        #     start — never double-drive it.
        #     NOTE (instance-less rows): the processing-check needs an
        #     INSTANCE handle, so an instance-less row skips it. That gap
        #     is covered by the ADAPTER's own slot discipline post-fix
        #     (the re-dispatch acquires the execution semaphore — a fire
        #     still holding the slot makes the re-drive time out and
        #     refuse), so a concurrent fire is never double-dispatched.
        if instance_id and self._task_is_processing(instance_id):
            result.skipped_processing += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_SLOW_START] execution=%s instance=%s "
                "— task RUNNING at deadline, NOT re-driven",
                str(execution_id)[:8], str(instance_id)[:8],
            )
            return

        # (2) Dead-lineage-safe: a GENUINELY terminal instance is never
        #     resurrected. Reached only after NO_DELIVERY, so this is a
        #     re-drive veto, never a liveness verdict.
        if instance_id:
            inst_status = self._instance_status(instance_id)
            # B24 (chat-bound instance lifecycle) — a fenced row is dead
            # lineage even when its status is RUNNING (the crash window);
            # the settled TERMINATED row is already vetoed by
            # _DEAD_INSTANCE_STATUSES. ADDITIVE — no other status changes.
            if inst_status in _DEAD_INSTANCE_STATUSES or self._instance_is_superseded(
                instance_id
            ):
                reason = (
                    f"dead_lineage: instance {instance_id} is {inst_status}"
                    if inst_status in _DEAD_INSTANCE_STATUSES
                    else f"dead_lineage: instance {instance_id} is superseded"
                )
                try:
                    _, rowcount = await asyncio.to_thread(
                        self._source_repo.terminalize_execution_redrive_failed,
                        execution_id, reason,
                        fire_began=fire_began,
                    )
                except Exception as exc:  # noqa: BLE001
                    result.errors += 1
                    self._log_db_error("dead_lineage_write", result, exc)
                    return
                self._record_terminalization(
                    "DEAD_LINEAGE", "terminal_dead_lineage", rowcount,
                    status, execution_id, inst_status, result,
                )
                return

        # (3) CAS stamp — at-most-one re-drive per reason (per tick).
        #     COUNT-ONLY: the stamp advances redriven_at + redrive_count;
        #     the STATUS is never written here (the A.1 invariant — a
        #     claimed-then-refused row keeps its prior truthful status).
        try:
            claim = await asyncio.to_thread(
                self._source_repo.claim_execution_redrive,
                execution_id, tick_stamp, max_redrives,
                max_redrive_attempts=max_attempts,
            )
        except Exception as exc:  # noqa: BLE001
            result.errors += 1
            self._log_cas_error("claim", result, exc,
                                execution=str(execution_id)[:8])
            return
        if claim in ("cap-exceeded", "attempts-exceeded"):
            reason = (
                f"redrive_cap: exceeded {max_redrives} re-drives"
                if claim == "cap-exceeded"
                else f"redrive_attempts: exceeded {max_attempts} attempts"
            )
            try:
                _, rowcount = await asyncio.to_thread(
                    self._source_repo.terminalize_execution_redrive_failed,
                    execution_id, reason,
                    fire_began=fire_began,
                )
            except Exception as exc:  # noqa: BLE001
                result.errors += 1
                self._log_db_error("cap_write", result, exc)
                return
            self._record_terminalization(
                "CAP_TERMINAL", "terminal_cap", rowcount,
                status, execution_id, reason, result,
            )
            return
        if claim == "lineage-exists":
            # DURABLE delivery evidence exists for this execution — the CAS
            # refused the re-drive. Its OWN marker + counter (never folded
            # into the generic CAS-lost class: a lost stamp and an existing
            # delivery are different facts).
            result.skipped_lineage_exists += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_LINEAGE_EXISTS] execution=%s — the "
                "re-drive CAS found durable delivery evidence for this "
                "execution; NOT re-driven (never a second delivery)",
                str(execution_id)[:8],
            )
            return
        if claim != "claimed":
            # CAS LOST (row gone / already stamped this tick / terminal) —
            # its own marker, never a "DB error" (the N4-corrected marker
            # discipline: distinct markers per failure class).
            result.skipped_cas_lost += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_CAS_LOST] execution=%s — the re-drive "
                "CAS was lost (row gone / already stamped this tick / "
                "terminal); no action taken",
                str(execution_id)[:8],
            )
            return

        # (4) The ACTION — F2 make-claimable + wake (never a direct claim).
        outcome = await self._redrive(candidate)
        out_status = str(outcome.get("status", "")) if isinstance(outcome, dict) else ""
        if out_status in _REDRIVE_ACCEPTED_STATUSES:
            # (5) The TRUTHFUL ADVANCE — only a successful re-drive may move
            #     the row to the open ``dispatched`` state, and only with a
            #     NON-NULL instance handle (A.1). A refused/failed re-drive
            #     leaves the prior truthful status in place.
            await self._advance_to_dispatched(candidate, outcome, result)
            task_wake = out_status == "pending_redrive" or bool(
                outcome.get("task_id")
            )
            if status in _STALE_OPEN_STATUSES and task_wake:
                result.recovered += 1
            else:
                result.redriven += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_REDRIVE] execution=%s instance=%s "
                "task=%s — re-drive accepted (make-claimable + wake / "
                "adapter re-dispatch; single consumer CAS)",
                str(execution_id)[:8],
                str(outcome.get("instance_id") or instance_id)[:8],
                str(outcome.get("task_id"))[:8],
            )
        else:
            result.skipped_redrive_refused += 1
            # §2.5: a refusal is a truthful, expected outcome — INFO, not
            # ERROR. Demote by SITE (never by matching a status literal).
            logger.info(
                "[SCHEDULED_SUPERVISOR_REDRIVE_REFUSED] execution=%s "
                "outcome=%r — re-drive did not claim work; the PRIOR "
                "truthful status is kept (attempt spent, budget untouched)",
                str(execution_id)[:8], outcome,
            )

    async def _advance_to_dispatched(
        self,
        candidate: dict[str, Any],
        outcome: dict[str, Any],
        result: SupervisorResult,
    ) -> bool:
        """Move a RE-DRIVEN row to the open ``dispatched`` state.

        The A.1 invariant: ``dispatched`` means a turn started, so the row
        carries a NON-NULL ``instance_id``. The handle comes from the
        re-drive's own dispatch (the adapter's receipt write used the same
        value); when the re-drive cannot name one, the row keeps its prior
        truthful status and the re-drive is re-armed (the cap bounds it).

        A delivery that already TERMINATED before this advance (the
        delivery-completed callback is bounded to the open states, so a
        callback that landed while the row sat in a re-drive-able state was
        skipped by it) is closed as ``executed`` instead of resting open
        forever — the outcome is the truth and must not be dropped.
        """
        execution_id = candidate.get("execution_id")
        instance_id = outcome.get("instance_id") or candidate.get("instance_id")
        if not execution_id or not instance_id:
            logger.warning(
                "[SCHEDULED_SUPERVISOR_ADVANCE_REFUSED] execution=%s — the "
                "re-drive named no instance handle; the row keeps its prior "
                "truthful status (a 'dispatched' receipt never carries a "
                "NULL instance_id)",
                str(execution_id)[:8],
            )
            return False
        job_item_id = outcome.get("job_item_id")
        terminal_outcome = await self._delivered_outcome(job_item_id)
        advance = getattr(
            self._source_repo, "advance_execution_redrive_dispatched", None
        )
        if advance is None:
            logger.error(
                "[SCHEDULED_SUPERVISOR_ADVANCE_UNAVAILABLE] execution=%s — "
                "the source repo exposes no advance_execution_redrive_"
                "dispatched; the row keeps its prior truthful status",
                str(execution_id)[:8],
            )
            return False
        try:
            row = await asyncio.to_thread(
                advance, execution_id, instance_id, outcome=terminal_outcome,
            )
        except Exception as exc:  # noqa: BLE001 — fail-soft, never raise
            result.errors += 1
            self._log_db_error("advance_write", result, exc,
                               execution=str(execution_id)[:8])
            return False
        return row is not None

    async def _delivered_outcome(self, job_item_id: Any) -> str | None:
        """The terminal outcome of the delivered turn, if it already ended.

        Read from the TASK row (the work_id == the job_item_id) — the
        delivery-completed callback is bounded to the open receipt states,
        so a callback that landed while the row was still in a
        re-drive-able state was SKIPPED by it; without this read the
        outcome would be dropped and the receipt would rest open forever.
        """
        if not job_item_id or self._task_repo is None:
            return None
        try:
            task = await asyncio.to_thread(
                self._task_repo.get_by_work_id, job_item_id,
            )
        except Exception:  # noqa: BLE001 — unresolvable ⇒ no outcome
            return None
        status = getattr(task, "status", None)
        if status == "completed":
            return "completed"
        if status == "failed":
            return "error"
        if status == "cancelled":
            return "cancelled"
        return None


__all__ = [
    "ScheduledFireSupervisor",
    "SupervisorResult",
    "KILL_SWITCH_ENV",
    "DEFAULT_INTERVAL_SECONDS",
    "DEFAULT_STALE_DEADLINE_SECONDS",
    "DEFAULT_LOOKBACK_HOURS",
    "DEFAULT_MAX_REDRIVES",
    "kill_switch_enabled",
]
