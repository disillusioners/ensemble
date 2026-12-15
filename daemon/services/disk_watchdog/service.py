"""``disk_watchdog.service`` — the composition root (the armed service).

Composes sampler → evaluator → fences → actuation → alerts → liveness
into ONE lifecycle owned by the daemon lifespan:

* ``arm(manager, loop)`` — resolve config, preload the ring from the
  ledger, start the sampler thread, ensure the backstop schedule,
  publish ``up=1``;
* ``disarm()`` — stop/join the sampler thread, publish ``up=0``.

THE TICK CYCLE (on the sampler thread — sync, cheap):
sample → ring → persist → evaluate (two-sample) → publish gauges →
on a sustained verdict, hand the follow-through (fences + dispatch +
alerts, async) to the daemon loop (``run_coroutine_threadsafe`` on the
bound loop; a fresh ``asyncio.run`` on OUR OWN thread as the fallback
— never on the main loop).

``run_now`` is the manual path: ONE fresh tick, then the SAME fences
(a manual run is a REQUEST into the same fence the scheduled fire
takes — rule 6 binds it; the CLI detector is suppress-only).

Module-global arm state backs ``get_disk_watchdog()`` — ``None`` until
armed; import-safe; no thread/IO at import.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from . import liveness, storage
from .actuation import Actuator
from .alerts import Alerter
from .config import WatchdogConfig, resolve_watchdog_config
from .evaluator import Evaluator, ReclaimVerdict
from .fences import LANE_STALL_S, LANE_WINDOW_S, POST_VOID_BACKOFF_S, Fences
from .sampler import DiskSampler, Sample

logger = logging.getLogger(__name__)

#: The arm env (default ON — the service is critical; disabling
#: requires an operator restart).
ARM_ENV = "ENSEMBLE_DISK_WATCHDOG_ENABLED"

#: W1/M15: the MANUAL-TICK mute. Set in the run_now CONTEXT and
#: propagated into the ``asyncio.to_thread`` worker by contextvars — a
#: scheduled tick (its own context) is NEVER muted.
_MANUAL_TICK: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "disk_watchdog_manual_tick", default=False
)

#: The backstop schedule label (idempotent upsert key).
BACKSTOP_LABEL = "disk-watchdog-backstop"

#: The backstop's SYSTEM IDENTITY (C2 fix-round 2). Stored in the row's
#: config as ``system_key``; the idempotent upsert matches THIS, never the
#: human label — a rename cannot shadow or duplicate the protected row.
BACKSTOP_SYSTEM_KEY = "disk_watchdog_backstop_v1"

#: Refusal-report dedupe window (seconds) — a REPEATED identical
#: refusal (rule 6 / census-UNKNOWN) alerts at most once per window
#: (rule 5 says REPORT, never silence — not "spam every tick").
REFUSAL_DEDUPE_S = 1800.0

#: The dedupe map bound (per-KEY last-alert timestamps; the oldest
#: entries drop first — bounded memory, fix-round 1).
ALERT_DEDUPE_CAP = 32

#: C1 — bounded wait when the follow-through is handed to the daemon
#: loop. The sampler thread WAITS so a dispatch failure cannot vanish.
FOLLOW_THROUGH_TIMEOUT_S = 60.0

#: W-3 — bounded drain of on-loop hand-off tasks at disarm (they are
#: TRACKED; a still-pending task is reported, never silently dropped).
HANDOFF_DRAIN_TIMEOUT_S = 10.0

#: W7 — a tick gap above this multiple of the interval is a STALL (the
#: watchdog was blind; say so rather than silently resume).
STALE_GAP_FACTOR = 3.0

#: S1 — sample retention (days) and the prune cadence (ticks). At the
#: default 60 s interval 1440 ticks ≈ one prune per day.
SAMPLE_RETENTION_DAYS = 7
SAMPLE_PRUNE_EVERY_TICKS = 1440

_SERVICE: "DiskWatchdogService | None" = None
_SERVICE_LOCK = threading.Lock()

#: M12: the identity scan could not be READ — distinct from "not found".
#: ``ensure_backstop_schedule`` must REFUSE to mint on this (a second
#: hourly row could fire), the same UNKNOWN⇒refuse posture the census uses.
_SCAN_UNREADABLE: object = object()


def get_disk_watchdog() -> "DiskWatchdogService | None":
    """The armed service handle, or ``None`` (not armed)."""
    return _SERVICE


def set_disk_watchdog(service: "DiskWatchdogService | None") -> None:
    global _SERVICE
    with _SERVICE_LOCK:
        _SERVICE = service


def arm_enabled() -> bool:
    """The arm env read (default ON; only an explicit '0'/'false' disables)."""
    raw = os.environ.get(ARM_ENV)
    if raw is None:
        return True
    return raw.strip().lower() not in {"0", "false", "no", "off"}


class DiskWatchdogService:
    """The composed watchdog (the ONLY object the tools see)."""

    def __init__(
        self,
        *,
        manager: Any,
        engine: Any,
        config: WatchdogConfig | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
        sampler: DiskSampler | None = None,
        evaluator: Evaluator | None = None,
        fences: Fences | None = None,
        actuator: Actuator | None = None,
        alerter: Alerter | None = None,
        ensure_backstop: bool = True,
    ) -> None:
        self.manager = manager
        self.engine = engine
        self.config = config or resolve_watchdog_config(engine)
        self.loop = loop
        self.sampler = sampler or DiskSampler(
            engine=engine,
            mount=self.config.mount,
            interval_s=float(self.config.sample_interval_s),
            on_sample=self._on_sample,
            # H6(c): the no-samples alert is INDEPENDENT of the
            # success-only consumer — the hook fires on every tick.
            on_tick=self._on_tick_health,
        )
        self.evaluator = evaluator or Evaluator(self.config)
        self.fences = fences or Fences(engine, self.config)
        self.actuator = actuator or Actuator(
            engine,
            self.config,
            evaluator=self.evaluator,
            fences=self.fences,
            # Resolve the daemon's own JobQueueService through the
            # manager (NOT the module-global handle — during the boot
            # tick the handle is not armed yet).
            job_queue_service_provider=lambda: getattr(
                manager, "_job_queue_service", None
            ),
            # ND-2: the DISPATCHED receipt for a lane that landed while
            # its dispatch was cancelled (rule 5 — never unannounced).
            alert_emitter=self._emit_dispatch_receipt,
            # D4: settlement-spawned tasks are TRACKED so disarm drains
            # them (a further cancel cannot strand a receipt).
            task_tracker=self._track_onloop_task,
            # G4: a PAUSED job queue never consumes a rule-6 window.
            queue_paused_probe=self._queue_paused,
        )
        self.alerter = alerter or Alerter(engine, manager=manager)
        self._ensure_backstop = ensure_backstop
        self._backstop_source_id: str | None = None
        # Per-KEY last-alert timestamps (fix-round 1): a single key slot
        # let alternating refusal keys alert on EVERY tick. A bounded
        # dict dedupes each key independently and drops the oldest when
        # the cap is reached.
        self._alert_last_at: dict[tuple, float] = {}
        self._armed_at: str | None = None
        # W1/M15: the manual-tick mute is the ``_MANUAL_TICK`` CONTEXT
        # variable — set only in run_now's own context (propagated into
        # its to_thread worker). A scheduled tick has its own context and
        # is NEVER muted (pre-fix, a plain bool permanently dropped it).
        # W-3: on-loop hand-off tasks — TRACKED so ``disarm`` drains them
        # and a failure can be escalated to an ALERT (never log-only).
        self._onloop_tasks: set = set()

    # ── lifecycle ───────────────────────────────────────────────────────

    async def arm(self) -> dict:
        """Arm at lifespan startup: preload, start the thread, backstop,
        publish up=1. Fail-soft: a degraded arm still runs the sampler
        (the NEUTRAL posture holds via the invalid config)."""
        self._armed_at = storage.now_iso()
        # Preload the ring from the ledger (the two-sample rule must
        # survive restarts — the persisted spine is the truth).
        try:
            seeded = self.sampler.preload(
                storage.load_recent_samples(self.engine, self.config.mount)
            )
            logger.info(
                "[disk-watchdog] ring preloaded from the ledger: %s samples",
                seeded,
            )
        except Exception:  # noqa: BLE001 — a preload failure degrades to a cold ring
            logger.warning(
                "[disk-watchdog] ring preload failed — starting cold",
                exc_info=True,
            )
        self.sampler.start()
        if self._ensure_backstop:
            try:
                self._backstop_source_id = await self.ensure_backstop_schedule()
            except Exception as exc:  # noqa: BLE001 — backstop failure
                # never blocks arming (the watchdog is the mechanism;
                # the schedule is the improvement)
                logger.warning(
                    "[disk-watchdog] backstop schedule ensure failed: %s",
                    exc,
                    exc_info=True,
                )
        liveness.publish(
            # N1: never publish up=1 before a REAL sample exists.
            up=bool(self.sampler.last_sample is not None),
            last_sample_age_s=self.sampler.last_sample_age_seconds(),
            sustained=bool(
                self.evaluator.last_verdict.sustained
                if self.evaluator.last_verdict
                else False
            ),
        )
        # One immediate tick so the gauges + ledger are warm at boot.
        try:
            await asyncio.to_thread(self.sampler.tick)
        except Exception:  # noqa: BLE001 — the boot tick is best-effort
            logger.warning(
                "[disk-watchdog] boot tick failed (the thread continues)",
                exc_info=True,
            )
        # H6: a sampler that produced NO sample is BLIND — publishing
        # up=1 would be a lie (the documented mitigation must be TRUE).
        if self.sampler.last_sample is None or getattr(
            self.sampler, "last_error", ""
        ):
            liveness.publish(
                up=False, last_sample_age_s=None, sustained=False
            )
            await self._alert_once(
                key=("no_samples",),
                severity="critical",
                state="firing",
                text=(
                    "disk watchdog sampler produced NO sample at boot "
                    f"(mount={self.config.mount!r}, last_error="
                    f"{getattr(self.sampler, 'last_error', '')!r}) — the "
                    "watchdog is BLIND (no evaluation, no dispatch); the "
                    "sampler thread keeps retrying."
                ),
                used_ratio=0.0,
                avail_bytes=0,
                payload={
                    "mount": self.config.mount,
                    "last_error": getattr(self.sampler, "last_error", ""),
                },
                cfg=self.config,
            )
        return await self.status()

    async def disarm(self) -> dict:
        """Stop/join the sampler thread; DRAIN on-loop hand-offs; up=0."""
        thread = self.sampler.stop()
        drained = 0
        drain_error: BaseException | None = None
        # W-3: drain tracked on-loop hand-off tasks (and any alert tasks
        # they spawned) under ONE deadline — never N×timeout. A leftover
        # is REPORTED, never silently dropped.
        drain_loop = asyncio.get_running_loop()
        deadline = drain_loop.time() + HANDOFF_DRAIN_TIMEOUT_S
        while True:
            pending = [t for t in list(self._onloop_tasks) if not t.done()]
            if not pending:
                break
            remaining = deadline - drain_loop.time()
            if remaining <= 0:
                for _leftover in pending:
                    logger.warning(
                        "[disk-watchdog] on-loop hand-off still pending at "
                        "disarm after %.0fs — abandoning (tracked task)",
                        HANDOFF_DRAIN_TIMEOUT_S,
                    )
                break
            try:
                done, _still = await asyncio.wait(pending, timeout=remaining)
                drained += len(done)
            except BaseException as exc:  # noqa: BLE001 — incl. CancelledError
                # A CANCELLED shutdown must still clear the set + publish
                # up=0; the cancellation is re-raised AFTER the cleanup.
                drain_error = exc
                logger.warning(
                    "[disk-watchdog] on-loop hand-off DRAIN interrupted "
                    "(%s) — cleaning up",
                    type(exc).__name__,
                )
                break
        self._onloop_tasks.clear()
        liveness.publish(
            up=False,
            last_sample_age_s=self.sampler.last_sample_age_seconds(),
            sustained=False,
        )
        if drain_error is not None:
            # Cleanup ran; the interruption (cancellation) still propagates.
            raise drain_error
        return {
            "stopped": True,
            "thread_joined": thread is not None,
            "handoffs_drained": drained,
        }

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Bind the daemon loop (called from the lifespan, which owns a
        running loop at arm time)."""
        self.loop = loop

    # ── the tick → follow-through handoff ───────────────────────────────

    def _on_sample(self, sample: Sample) -> None:
        """The sampler-thread consumer: evaluate + publish + hand off.

        Runs ON the sampler thread. The async follow-through goes to
        the bound loop; without a bound loop it runs on THIS thread in
        a fresh loop (our own daemon thread — never the main loop).
        """
        if _MANUAL_TICK.get():
            # W1/M15: run_now drives its own follow-through for this
            # sample — the consumer must not double it. The mute is the
            # run_now CONTEXT (propagated into its to_thread worker); a
            # scheduled tick's own context is never muted.
            return
        try:
            samples = self.sampler.ring_snapshot()
            verdict = self.evaluator.evaluate(samples)
        except Exception:  # noqa: BLE001 — the evaluator never kills the tick
            logger.warning(
                "[disk-watchdog] evaluation failed on tick", exc_info=True
            )
            # H8: the identical-outcome sibling (config-degraded) ALERTS —
            # so must this (per-key dedupe bounds the spam).
            self._hand_off(
                self._alert_once(
                    key=("evaluator_failed",),
                    severity="critical",
                    state="firing",
                    text=(
                        "disk watchdog evaluator FAILED on a tick — the "
                        "breach decision did not run (reported, never "
                        "silent); the sampler thread continues."
                    ),
                    used_ratio=0.0,
                    avail_bytes=0,
                    payload={"mount": self.config.mount},
                    cfg=self.config,
                )
            )
            return
        try:
            liveness.publish(
                up=bool(
                    self.sampler.running
                    and self.sampler.last_sample is not None
                ),
                last_sample_age_s=self.sampler.last_sample_age_seconds(),
                sustained=bool(verdict.sustained),
            )
        except Exception:  # noqa: BLE001 — liveness is advisory, never silent
            logger.warning(
                "[disk-watchdog] liveness publish failed", exc_info=True
            )
        # W7: a long gap since the PREVIOUS tick means the sampler stalled
        # (thread starvation, DB lock) — the watchdog must SAY so.
        self._maybe_alert_stale_sample()
        if verdict.sustained or not verdict.config_valid:
            # C3: the DEGRADED alert is emitted through the SAME follow-
            # through (its first branch), independent of ``sustained`` —
            # a degraded config is not a breach, but it must still be
            # SAID (rule 5). Before this fix the degraded emitter was
            # unreachable dead code.
            self._schedule_follow_through(verdict, reason="scheduled tick")
        self._maybe_prune_samples()

    def _on_handed_task_done(self, task: Any) -> None:
        """Done-callback for a SCHEDULED hand-off (the loop-thread path).

        C1's contract is "a failure cannot vanish"; W-3 strengthens it to
        RULE 5 — a failure is not merely LOGGED, it is ALERTED (reported,
        never silent). On the loop thread the caller cannot block-wait
        without stalling the very loop the coroutine needs (the
        fix-round-3 self-deadlock guard in ``_hand_off``), so this
        callback carries the escalation instead of ``.result()``.
        """
        self._onloop_tasks.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is None:
            return
        logger.warning(
            "[disk-watchdog] handed coroutine failed (loop thread, "
            "scheduled) — escalating to an alert",
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # loop already gone — the log stands
            return
        alert_task = loop.create_task(self._alert_handoff_failure(exc))
        self._onloop_tasks.add(alert_task)
        alert_task.add_done_callback(self._discard_task)

    def _discard_task(self, task: Any) -> None:
        """Completion callback for escalation tasks (no recursion)."""
        self._onloop_tasks.discard(task)
        if not task.cancelled():
            task.exception()  # retrieve — never leave an unretrieved exc

    def _alert_lane_unknown(self, lane_ref: str, anchor: Any, *, detail: str) -> None:
        """B1/D3: an UNREADABLE lane surface is UNKNOWN — SAY it."""
        self._hand_off(
            self._alert_once(
                key=("lane_outcome_unknown", lane_ref),
                severity="caution",
                state="firing",
                text=(
                    "disk watchdog cannot READ the state of reclaim lane "
                    f"{lane_ref} ({detail}) — the rule-6 anchor stands but "
                    "the lane's outcome is UNKNOWN; manual verification "
                    "advised."
                ),
                used_ratio=0.0,
                avail_bytes=0,
                payload={
                    "lane_ref": lane_ref,
                    "anchor_id": getattr(anchor, "id", None),
                    "detail": detail,
                },
                cfg=self.config,
            )
        )

    def _lane_error_text(self, job: Any, lane_ref: str) -> str:
        """K1/L2: the REAL error text is ``Task.error`` (written by
        ``fail_task``). L2: correlate the task by ``Task.work_id ==
        job.job_id`` — the documented 1:1 (``get_by_work_id``;
        ``job_processor.py`` warns against instance-freshest, which a
        REUSED instance breaks: a later clean task would hide the error).
        The instance-newest read is only a FALLBACK. The DLQ's
        ``error_message`` is written EMPTY by both producers; ``reason``
        rides along as secondary context. The alert distinguishes
        row-present-no-error / read-failed / row-absent — never a bare
        "unknown".
        """
        instance_id = str(getattr(job, "instance_id", "") or "")
        job_id = str(getattr(job, "job_id", "") or "") or lane_ref
        task_error = ""
        task_state = "absent"
        try:
            from sqlmodel import Session, select

            from daemon.repositories.task.models import Task

            with Session(self.engine) as session:
                row = session.exec(
                    select(Task).where(Task.work_id == job_id)
                ).first()
                if row is None and instance_id:
                    # documented WEAKER fallback (reused-instance hazard)
                    row = session.exec(
                        select(Task)
                        .where(Task.instance_id == instance_id)
                        .order_by(Task.id.desc())
                    ).first()
            if row is None:
                task_state = "absent"
            elif getattr(row, "error", None):
                task_error = str(row.error)
                task_state = "present"
            else:
                task_state = "present-no-error"
        except Exception:  # noqa: BLE001 — the alert still fires
            task_state = "read-failed"
            logger.warning(
                "[disk-watchdog] task error read failed for %s",
                job_id, exc_info=True,
            )
        dlq_reason = ""
        try:
            from sqlmodel import Session, select

            from daemon.repositories.job_queue.models import DeadLetterItem

            with Session(self.engine) as session:
                row = session.exec(
                    select(DeadLetterItem).where(
                        DeadLetterItem.job_id == lane_ref
                    )
                ).first()
            if row is not None and getattr(row, "reason", None):
                dlq_reason = str(row.reason)
        except Exception:  # noqa: BLE001 — the alert still fires
            logger.warning(
                "[disk-watchdog] dead-letter read failed for %s",
                lane_ref, exc_info=True,
            )
        if task_error:
            base = task_error
        elif task_state == "present-no-error":
            base = "task row present (no error text)"
        elif task_state == "read-failed":
            base = "task read failed"
        else:
            base = "no dead-letter text; task row absent"
        if dlq_reason:
            return f"{base} (dlq reason: {dlq_reason})"
        return base

    def _check_lane_outcome(self) -> None:
        """I2: a DEAD lane must never stay silent behind a 24 h anchor.

        Reads the LATEST anchor (rule 6) and, when it carries a
        ``lane_ref``, the JobItem through the daemon's OWN repositories
        (K4(a) term 1: in-process, no DSN). TERMINAL FAILED/DEAD ⇒ VOID
        the anchor (a retry becomes admissible) + a loud alert carrying
        the job's error; QUEUED/ACTIVE/DONE ⇒ the anchor stands; an
        UNREADABLE row ⇒ UNKNOWN ⇒ alert (never assume success).
        """
        try:
            anchor = storage.latest_anchor(
                self.engine, self.fences.population()
            )
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning(
                "[disk-watchdog] lane-outcome anchor read failed",
                exc_info=True,
            )
            return
        if anchor is None:
            return
        lane_ref = str(getattr(anchor, "lane_ref", "") or "")
        if not lane_ref:
            return
        # K5/L1: IN-WINDOW anchors only — and TZ-SAFE. Both stamps are
        # the naive-UTC ``now_iso`` format, so compare naive-to-naive
        # EXACTLY like the rule-6 window. ``.timestamp()`` on a naive
        # stamp assumes LOCAL time: on UTC+7 the age shifted by 7 h and a
        # 17–24 h old failed lane was judged out-of-window and NEVER
        # voided (I2 silence).
        try:
            dispatched = datetime.fromisoformat(str(anchor.dispatched_at))
            now = datetime.fromisoformat(storage.now_iso())
            age_s = (now - dispatched).total_seconds()
        except (TypeError, ValueError):
            return  # unparseable/mixed stamps — never void on unknown age
        if age_s > LANE_WINDOW_S:
            return
        qs = getattr(self.manager, "_job_queue_service", None)
        repo = getattr(qs, "_repository", None) if qs is not None else None
        if repo is None:
            # B1: an UNREADABLE job surface is UNKNOWN — never a silent pass
            # (a dead lane would otherwise bar 24 h without a word).
            logger.warning(
                "[disk-watchdog] no job repository to read lane %s — "
                "UNKNOWN", lane_ref,
            )
            self._alert_lane_unknown(
                lane_ref,
                anchor,
                detail="job repository unavailable",
            )
            return
        try:
            job = repo.get(lane_ref)
        except Exception as exc:  # noqa: BLE001 — UNKNOWN, never "fine"
            logger.warning(
                "[disk-watchdog] lane-outcome job read FAILED for %s "
                "(%s) — UNKNOWN", lane_ref, exc,
            )
            self._alert_lane_unknown(
                lane_ref,
                anchor,
                detail=f"read error: {type(exc).__name__}: {exc}",
            )
            return
        if job is None:
            return  # not visible yet — never assume failure
        # B1: the REAL JobItem shape (models.py:317-416): admission_state
        # is only queued|active|done|dead; a FAILED job is stored as
        # ``done`` + ``terminal_reason='failed'`` / ``failed_at``.
        state = str(getattr(job, "admission_state", "") or "").lower()
        # L3: normalize the case — a ``Completed`` writer must never void
        # a completed lane.
        terminal_reason = str(
            getattr(job, "terminal_reason", "") or ""
        ).lower()
        failed_at = getattr(job, "failed_at", None)
        if state == "dead":
            failed, why = True, "dead"
        elif state == "done":
            if terminal_reason == "completed":
                # K3: ``completed`` WINS over a stale failed_at — a rearm
                # flips done->active without clearing failed_at, so a
                # later completion must never void on the stale stamp.
                failed, why = False, ""
            elif terminal_reason == "":
                # K3/K4: a legacy row without the discriminator fails
                # only with an explicit failed_at.
                failed = failed_at is not None
                why = "failed_at" if failed else ""
            else:
                # K4 (ruled): ANY discriminated non-completed terminal
                # (failed / cancelled / aborted / orphan_retired / …)
                # means the reclaim did NOT run — the disk is still full.
                failed, why = True, terminal_reason
        else:
            failed, why = False, ""
        if not failed:
            # L3: a lane stuck queued/active beyond the bound will NEVER
            # terminalize on its own — a PRE-EXISTING silence. Say it once.
            if state in ("queued", "active") and age_s > LANE_STALL_S:
                self._hand_off(
                    self._alert_once(
                        key=("lane_outcome_stalled", lane_ref),
                        severity="caution",
                        state="firing",
                        text=(
                            f"disk watchdog reclaim lane {lane_ref} is "
                            f"STUCK (state={state}, dispatched "
                            f"{age_s / 3600:.1f} h ago) — the lane may "
                            "never terminalize; the rule-6 anchor stands "
                            "until the window expires. Manual check advised."
                        ),
                        used_ratio=0.0,
                        avail_bytes=0,
                        payload={
                            "lane_ref": lane_ref,
                            "state": state,
                            "anchor_age_s": age_s,
                            "stall_s": LANE_STALL_S,
                        },
                        cfg=self.config,
                    )
                )
            return
        error = self._lane_error_text(job, lane_ref)
        logger.error(
            "[disk-watchdog] reclaim lane %s TERMINAL %s (%s): %s — "
            "VOIDING the rule-6 anchor + refusing retries for %ss "
            "(post-void backoff)",
            lane_ref, state or "?", why or "?", error, POST_VOID_BACKOFF_S,
        )
        try:
            self.fences.void_anchor(int(getattr(anchor, "id")))
        except Exception:  # noqa: BLE001 — the alert still fires
            logger.exception(
                "[disk-watchdog] lane-outcome anchor VOID failed "
                "(anchor id=%s)", getattr(anchor, "id", None),
            )
        # K2: the void clears the spurious 24 h bar; THIS row is the
        # retry backoff (the anchor used to be the only one).
        try:
            storage.set_backoff(
                self.engine,
                self.fences.population(),
                (
                    datetime.now(timezone.utc)
                    + timedelta(seconds=POST_VOID_BACKOFF_S)
                ).isoformat(),
            )
        except Exception:  # noqa: BLE001 — the alert still fires
            logger.exception(
                "[disk-watchdog] post-void backoff write FAILED — a "
                "failing lane may re-dispatch each tick"
            )
        self._hand_off(
            self._alert_once(
                key=("lane_start_failed", lane_ref),
                severity="critical",
                state="firing",
                text=(
                    f"disk watchdog reclaim lane {lane_ref} TERMINAL "
                    f"(state={state}, reason={why or '?'}, error={error}) "
                    "— the reclaim did NOT run; the rule-6 anchor was "
                    f"VOIDED and a retry is refused for "
                    f"{POST_VOID_BACKOFF_S}s (post-void backoff) so the "
                    "disk problem is worked once, not every tick."
                ),
                used_ratio=0.0,
                avail_bytes=0,
                payload={
                    "lane_ref": lane_ref,
                    "state": state,
                    "terminal_reason": why,
                    "error": error,
                    "anchor_id": getattr(anchor, "id", None),
                    "backoff_s": POST_VOID_BACKOFF_S,
                },
                cfg=self.config,
            )
        )

    def _queue_paused(self) -> bool:
        """I1/G4: is the job queue PAUSED? NEVER fail-open.

        The watchdog's jobs carry no ``project_id``, so the queue's own
        downstream pause checks never see them — resolve the DEFAULT
        project through the repository's REAL accessors (``get_default``
        does NOT exist on SQLModelProjectRepository: get / get_by_name /
        get_by_shortname / list_projects). A MISSING repo or an
        UNREADABLE/missing row RAISES: the actuator treats a raising probe
        as PAUSED (fail-closed) — a broken read must never read as "not
        paused" (the pre-I1 ``except → return False`` made the actuator's
        fail-closed branch unreachable).
        """
        repo = getattr(self.manager, "_project_repository", None)
        if repo is None:
            raise RuntimeError(
                "project repository unavailable — cannot verify the "
                "job-queue pause state"
            )
        from daemon import constants as _constants

        project = None
        project_id = getattr(_constants, "SYSTEM_DEFAULT_PROJECT_ID", None)
        getter = getattr(repo, "get", None)
        if project_id and callable(getter):
            project = getter(project_id)
        if project is None:
            by_name = getattr(repo, "get_by_name", None)
            default_name = getattr(
                _constants, "SYSTEM_DEFAULT_PROJECT_NAME", "__system_default__"
            )
            if callable(by_name):
                project = by_name(default_name)
        if project is None:
            raise RuntimeError(
                "default project not found — cannot verify the job-queue "
                "pause state"
            )
        # I1 hardening: NO permissive default — a project row without the
        # flag is a schema surprise and must RAISE (fail-closed upstream).
        return bool(project.job_queue_paused)

    def _track_onloop_task(self, task: Any) -> None:
        """D4: track an actuator-spawned announce/alert task for the drain."""
        self._onloop_tasks.add(task)
        task.add_done_callback(self._discard_task)

    async def _emit_dispatch_receipt(
        self,
        *,
        severity: str,
        text: str,
        payload: dict,
        used_ratio: float = 0.0,
        avail_bytes: int = 0,
    ) -> None:
        """NEW-1: the SAME receipt key as ``follow_through``'s DISPATCHED
        alert — a lane is announced EXACTLY ONCE whichever path fires,
        with the REAL telemetry."""
        await self._alert_once(
            key=(
                tuple(payload["alert_key"])
                if payload.get("alert_key")
                else ("dispatched_lane", str(payload.get("lane_ref", "")))
            ),
            severity=severity,
            state="firing",
            text=text,
            used_ratio=used_ratio,
            avail_bytes=avail_bytes,
            payload=payload,
            cfg=self.config,
        )

    def _schedule_handoff_alert(self, loop, exc: BaseException) -> None:
        """W-3 residual: escalate a BOUND-LOOP hand-off failure to an
        ALERT (rule 5) — scheduled ON the loop (thread-safe) and TRACKED
        so ``disarm`` drains it. Best-effort: never raises into the
        sampler thread."""
        try:
            loop.call_soon_threadsafe(self._spawn_handoff_alert, exc)
        except RuntimeError:  # loop closed — the log stands
            logger.warning(
                "[disk-watchdog] hand-off alert could not be scheduled "
                "(loop closed)"
            )

    def _spawn_handoff_alert(self, exc: BaseException) -> None:
        """Runs ON the loop: create + track the hand-off alert task."""
        task = asyncio.get_running_loop().create_task(
            self._alert_handoff_failure(exc)
        )
        self._onloop_tasks.add(task)
        task.add_done_callback(self._discard_task)

    async def _alert_handoff_failure(self, exc: BaseException) -> None:
        """W-3 / rule 5: SAY an on-loop hand-off failure (alert, not log)."""
        try:
            await self._alert_once(
                key=("handoff_failure",),
                severity="caution",
                state="firing",
                text=(
                    "disk watchdog on-loop hand-off FAILED "
                    f"({type(exc).__name__}: {exc}) — the follow-through "
                    "may be incomplete; reported, never silent."
                ),
                used_ratio=0.0,
                avail_bytes=0,
                payload={"error": f"{type(exc).__name__}: {exc}"},
                cfg=self.config,
            )
        except Exception:  # noqa: BLE001 — alerting never kills the loop
            logger.exception(
                "[disk-watchdog] hand-off failure ALERT could not be emitted"
            )

    def _hand_off(self, coro: Any) -> None:
        """Hand ONE coroutine to the daemon loop (or run it on THIS
        thread in a fresh loop). The sampler thread WAITS (bounded) so
        a failure cannot vanish (C1).

        SELF-DEADLOCK GUARD (fix-round 3): when the caller IS the bound
        loop's own thread, ``future.result()`` would block that loop
        for ``FOLLOW_THROUGH_TIMEOUT_S`` — the coroutine cannot run on
        a blocked loop, so the hand-off stalls (bounded deadlock) and
        the follow-through is lost. Detect that case and SCHEDULE the
        coroutine instead of blocking; the done-callback keeps the
        never-silent contract.
        """
        loop = self.loop
        if loop is not None and loop.is_running():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:  # no running loop on THIS thread
                running = None
            if running is loop:
                # ON the loop thread — never block it on .result().
                # W-3: TRACKED so disarm drains it; failures ALERT.
                task = loop.create_task(coro)
                self._onloop_tasks.add(task)
                task.add_done_callback(self._on_handed_task_done)
                return
            future = None
            try:
                future = asyncio.run_coroutine_threadsafe(coro, loop)
                future.result(timeout=FOLLOW_THROUGH_TIMEOUT_S)
            except Exception as exc:  # noqa: BLE001 — never kill the sampler
                # M11: close ONLY when the coroutine can never run (the
                # hand-off never registered, or the loop is gone) — a
                # still-pending follow-through must NOT be killed.
                if future is None or future.done() or loop.is_closed():
                    try:
                        coro.close()
                    except Exception:  # noqa: BLE001
                        logger.exception(
                            "[disk-watchdog] hand-off coroutine close failed"
                        )
                logger.warning(
                    "[disk-watchdog] handed coroutine failed (bound loop) "
                    "— escalating to an alert",
                    exc_info=True,
                )
                # W-3 residual: ALERT (rule 5), tracked for the drain.
                self._schedule_handoff_alert(loop, exc)
        else:
            try:
                asyncio.run(coro)
            except Exception as exc:  # noqa: BLE001 — contained, ALERTED
                logger.warning(
                    "[disk-watchdog] handed coroutine failed (thread loop) "
                    "— escalating to an alert",
                    exc_info=True,
                )
                # No bound loop here: the alert runs to completion on a
                # fresh loop of our own (nothing left to track — it
                # finishes before we return).
                try:
                    asyncio.run(self._alert_handoff_failure(exc))
                except Exception:  # noqa: BLE001 — alerting is fail-open
                    logger.exception(
                        "[disk-watchdog] hand-off failure ALERT failed "
                        "(thread loop)"
                    )

    def _schedule_follow_through(
        self, verdict: ReclaimVerdict, *, reason: str
    ) -> None:
        """Hand the async follow-through to the daemon loop (or run it
        on our own thread in a fresh loop)."""
        self._hand_off(self.follow_through(verdict, reason=reason))

    # ── W7: stall detection ─────────────────────────────────────────────

    def _maybe_alert_stale_sample(self) -> None:
        """Alert when the sampler stalled between ticks (W7).

        ``last_tick_gap_s`` is the gap that just ENDED; a gap above
        ``STALE_GAP_FACTOR × interval`` means the watchdog was blind for
        that span. Deduped per key so a flapping thread does not spam.
        """
        gap = getattr(self.sampler, "last_tick_gap_s", None)
        if gap is None:
            return
        threshold = STALE_GAP_FACTOR * float(self.sampler.interval_s)
        if gap <= threshold:
            return
        self._hand_off(self._emit_stale_sample_alert(gap, threshold))

    async def _emit_stale_sample_alert(
        self, gap_s: float, threshold_s: float
    ) -> None:
        await self._alert_once(
            key=("sample_stale",),
            severity="caution",
            state="firing",
            text=(
                f"disk watchdog sampler STALLED — {gap_s:.0f}s since the "
                f"previous sample (interval {self.sampler.interval_s:.0f}s, "
                f"threshold {threshold_s:.0f}s). The watchdog was blind "
                "for that span; samples have resumed."
            ),
            used_ratio=0.0,
            avail_bytes=0,
            payload={"gap_s": gap_s, "threshold_s": threshold_s},
            cfg=self.config,
        )

    def _on_tick_health(self, sample: Sample | None) -> None:
        """H6(c): the NO-SAMPLES alert, INDEPENDENT of ``_on_sample``.

        The sampler's consumer fires only on SUCCESS — a tick that fails
        every time (bad mount, statvfs OSError) would otherwise leave the
        watchdog blind AND silent. This hook fires on EVERY tick: when no
        sample exists or the newest is older than 3x interval, SAY it
        (per-key dedupe bounds the spam; the thread keeps retrying).
        """
        # I2: the lane-outcome check runs on EVERY tick (success or not).
        self._check_lane_outcome()
        if sample is not None:
            return
        age = self.sampler.last_sample_age_seconds()
        threshold = STALE_GAP_FACTOR * float(self.sampler.interval_s)
        if age is not None and age <= threshold:
            return
        self._hand_off(
            self._alert_once(
                key=("no_samples",),
                severity="critical",
                state="firing",
                text=(
                    "disk watchdog produced NO sample (mount="
                    f"{self.config.mount!r}, last_error="
                    f"{getattr(self.sampler, 'last_error', '')!r}, "
                    f"age_s={age}) — the watchdog is BLIND (no evaluation, "
                    "no dispatch); the sampler thread keeps retrying."
                ),
                used_ratio=0.0,
                avail_bytes=0,
                payload={
                    "mount": self.config.mount,
                    "last_error": getattr(self.sampler, "last_error", ""),
                    "age_s": age,
                },
                cfg=self.config,
            )
        )

    # ── S1: sample retention ────────────────────────────────────────────

    def _maybe_prune_samples(self) -> None:
        """Prune samples past the retention window (S1), each N ticks."""
        every = SAMPLE_PRUNE_EVERY_TICKS
        if every <= 0:
            return
        count = int(getattr(self.sampler, "tick_count", 0) or 0)
        if count == 0 or count % every != 0:
            return
        try:
            pruned = storage.prune_samples(
                self.engine,
                older_than_iso=storage.iso_days_ago(SAMPLE_RETENTION_DAYS),
            )
            if pruned:
                logger.info(
                    "[disk-watchdog] pruned %d sample(s) older than %d days",
                    pruned,
                    SAMPLE_RETENTION_DAYS,
                )
        except Exception:  # noqa: BLE001 — retention is best-effort
            logger.warning(
                "[disk-watchdog] sample prune failed (retention continues)",
                exc_info=True,
            )

    async def follow_through(
        self, verdict: ReclaimVerdict, *, reason: str = ""
    ) -> dict:
        """The async half of a sustained verdict: fences → dispatch →
        alerts (rule 5: report, never silence)."""
        outcome: dict = {"sustained": bool(verdict.sustained), "reason": reason}
        severity = "critical" if verdict.relay else "caution"

        # Config-degraded: the NEUTRAL posture — dispatch fail-closed,
        # alert fail-open.
        if not verdict.config_valid:
            await self._alert_once(
                key=("config_degraded",),
                severity="critical",
                state="firing",
                text=(
                    "disk watchdog config DEGRADED — destructive trigger "
                    "fail-closed; alert fail-open. NO lane dispatched."
                ),
                used_ratio=verdict.used_ratio,
                avail_bytes=verdict.avail_bytes,
                payload={"reason": verdict.reason},
                cfg=self.config,
            )
            outcome["dispatched"] = False
            outcome["refused"] = "config degraded (fail-closed)"
            return outcome

        # The fences (rule 6 + rule 3) — the pre-dispatch read.
        decision = self.fences.pre_dispatch(verdict.kind)
        if not decision.admissible:
            refused_text = (
                "disk watchdog sustained breach — reclaim lane REFUSED by "
                "fences: " + decision.reason_text
            )
            await self._alert_once(
                key=("fence_refusal", decision.reason_text[:120]),
                severity=severity,
                state="firing",
                text=refused_text,
                used_ratio=verdict.used_ratio,
                avail_bytes=verdict.avail_bytes,
                payload={
                    "census": decision.census,
                    "reasons": list(decision.reasons),
                },
                cfg=self.config,
            )
            outcome["dispatched"] = False
            outcome["refused"] = decision.reason_text
            return outcome

        # The authorised dispatch (verdict-gated; the evaluator's token
        # is burned inside). C1: the dispatcher is a COROUTINE — it must
        # be awaited, or the enqueue never happens and the receipt names
        # a phantom lane.
        result = await self.actuator.dispatch_reclaim_lane(
            verdict, reason=reason
        )
        outcome["dispatched"] = result.dispatched
        if result.dispatched:
            # NEW-1: ONE DISPATCHED alert per lane — the same key the
            # settlement receipt uses (the dedupe makes it exactly one),
            # carrying the REAL telemetry from the verdict.
            await self._alert_once(
                key=("dispatched_lane", result.lane_ref),
                severity=severity,
                state="firing",
                text=(
                    f"disk watchdog sustained breach — reclaim lane "
                    f"DISPATCHED: kind={verdict.kind} "
                    f"agent={result.agent_id} lane_ref={result.lane_ref}"
                ),
                used_ratio=verdict.used_ratio,
                avail_bytes=verdict.avail_bytes,
                payload={
                    "lane_ref": result.lane_ref,
                    "agent": result.agent_id,
                    "kind": verdict.kind,
                },
                cfg=self.config,
            )
            outcome["lane_ref"] = result.lane_ref
            outcome["agent"] = result.agent_id
        else:
            await self._alert_once(
                key=("dispatch_refused", result.refused_reason[:120]),
                severity=severity,
                state="firing",
                text=(
                    "disk watchdog sustained breach — dispatch REFUSED: "
                    + result.refused_reason
                ),
                used_ratio=verdict.used_ratio,
                avail_bytes=verdict.avail_bytes,
                payload={"reason": result.refused_reason},
                cfg=self.config,
            )
            outcome["refused"] = result.refused_reason
        return outcome

    # ── the manual path (the tools' contract) ───────────────────────────

    async def run_now(
        self,
        *,
        reason: str,
        requester_instance_id: str = "",
        requester_agent_id: str = "",
    ) -> dict:
        """A manual cycle: ONE fresh tick + the SAME fences.

        The evaluator remains the ONLY authoriser — a manual run that
        does not carry a sustained verdict dispatches NOTHING, and a
        sustained one is bound by rule 6 / rule 3 identically.
        """
        # M15: NEVER run the tick (statvfs + a synchronous PG commit) on
        # the daemon event loop — offload it. W1: the mute is a CONTEXT
        # variable set before the offload; contextvars propagate into the
        # to_thread worker, so exactly THIS tick's consumer is muted — a
        # scheduled tick's own context is never muted.
        token = _MANUAL_TICK.set(True)
        try:
            sample = await asyncio.to_thread(self.sampler.tick)
        finally:
            _MANUAL_TICK.reset(token)
        samples = self.sampler.ring_snapshot()
        verdict = self.evaluator.evaluate(samples)
        liveness.publish(
            up=bool(
                self.sampler.running
                and self.sampler.last_sample is not None
            ),
            last_sample_age_s=self.sampler.last_sample_age_seconds(),
            sustained=bool(verdict.sustained),
        )
        base = {
            "armed": True,
            "reason": reason,
            "requester": {
                "instance_id": requester_instance_id,
                "agent_id": requester_agent_id,
            },
            "verdict": self._verdict_view(verdict),
            "sample": self._sample_view(sample),
        }
        if not verdict.config_valid:
            # C3: a DEGRADED config is not a breach but it MUST be said
            # (rule 5) — the manual path emits through the same follow-
            # through, whose first branch is the degraded alert. Nothing
            # is dispatched (fail-closed).
            follow = await self.follow_through(
                verdict,
                reason=f"manual run by {requester_agent_id or 'unknown'}: {reason}",
            )
            base.update(follow)
            base["dispatched"] = False
            base["result"] = (
                "config degraded (NEUTRAL): destructive trigger "
                f"fail-closed; alert fail-open — {verdict.reason}"
            )
            return base
        if not verdict.sustained:
            base["dispatched"] = False
            base["result"] = (
                "not authorised: no sustained breach (two-sample rule "
                f"unmet) — {verdict.reason}"
            )
            return base
        follow = await self.follow_through(
            verdict, reason=f"manual run by {requester_agent_id or 'unknown'}: {reason}"
        )
        base.update(follow)
        return base

    async def set_watch(self, instance_id: str, active: bool) -> dict:
        """Subscribe/unsubscribe ONE instance (the watch tool's shape)."""
        if not instance_id:
            return {"armed": True, "error": "instance_id required"}
        try:
            view = storage.set_watcher(self.engine, instance_id, bool(active))
        except Exception as exc:  # noqa: BLE001 — tools never raise
            return {
                "armed": True,
                "error": f"watch update failed: {type(exc).__name__}: {exc}",
            }
        return {"armed": True, **view}

    async def status(self) -> dict:
        """The read-only status surface (every agent)."""
        verdict = self.evaluator.last_verdict
        census, census_error = self.fences.census_live_by_kind()
        anchors = []
        for kind in ("disk-cleanup", "worktree-reclaim"):
            ok, next_allowed, view = self.fences.check_lane_window(kind)
            # W2: the anchor VIEW carries the ANCHOR's kind — letting it
            # inline after the requested key silently rewrote ``kind`` on
            # a cross-kind anchor (the 24 h window is population-only, so
            # a disk-cleanup anchor is read while asking about
            # worktree-reclaim). The requested kind WINS; the anchor's own
            # kind is reported separately.
            entry: dict = {
                key: value for key, value in view.items() if key != "kind"
            }
            if "kind" in view:
                entry["anchor_kind"] = view["kind"]
            entry["admissible"] = ok
            entry["next_allowed_at"] = next_allowed
            entry["kind"] = kind
            anchors.append(entry)
        return {
            "armed": True,
            "config": self.config.as_dict(),
            "sampler": {
                "running": self.sampler.running,
                "interval_s": self.sampler.interval_s,
                "tick_count": self.sampler.tick_count,
                "ring_depth": len(self.sampler.ring_snapshot()),
                "last_error": self.sampler.last_error,
                "persist_errors": self.sampler.persist_errors,
                "avg_sample_cost_ms": self.sampler.avg_sample_cost_ms(),
                "last_sample_cost_ms": self.sampler.last_sample_cost_ms(),
                "last_sample_age_s": self.sampler.last_sample_age_seconds(),
            },
            "last_sample": self._sample_view(self.sampler.last_sample),
            "verdict": self._verdict_view(verdict),
            "census": {
                "counts": census,
                "error": census_error,
            },
            "anchors": anchors,
            "watchers": self._watchers_view(),
            "backstop_schedule_id": self._backstop_source_id,
            "backstop_label": BACKSTOP_LABEL,
            "armed_at": self._armed_at,
            "authoriser": (
                "THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a "
                "reclaim dispatch; the CLI detector is suppress-only"
            ),
        }

    # ── the backstop schedule (hourly, system-owned, protected) ─────────

    async def ensure_backstop_schedule(self) -> str | None:
        """Idempotent upsert of the hourly backstop schedule (SYSTEM-OWNED).

        WHY THIS EXISTS (and what it is NOT): the backstop
        improves the system — an hourly agent pass that reads the
        published sustained-breach gauge and acts on a STUCK breach.
        It is NOT the mechanism: the two-sample logic lives in THIS
        watchdog; the schedule's condition reads the gauge
        (``ensemble_disk_watchdog_sustained_breach >= 1``) through
        ``daemon/services/schedule_condition.py``. NEVER the old
        avail-bytes condition (``ensemble_disk_avail_bytes < ...``) —
        that predicate is banned here (the negative pin test).

        SYSTEM-OWNED (``system_owned=True``): agent cancel refuses and
        the supersede release skips it (the cycle-1 protection pair).
        Idempotent by SYSTEM IDENTITY (``config['system_key']``) — see
        the upsert below; a label squatter is never adopted. The row is
        created enabled + autostart (the boot filter honours
        status/enabled).
        """
        repo = getattr(self.manager, "_source_repository", None)
        if repo is None:
            logger.warning(
                "[disk-watchdog] no source repository — backstop schedule "
                "not ensured"
            )
            return None
        # H1: the scheduling module is a LAZY mount — its ``configure(...)``
        # runs on FIRST access of ``manager.scheduling_service``. The
        # watchdog arms BEFORE anything else touches that seam, so on a
        # FIRST boot the backstop's start failed with "scheduling_service is
        # not configured: source_registry missing" and the row stayed
        # ``status=starting`` (retry next boot). Touch the seam HERE
        # (idempotent, manager-owned wiring) so the FIRST boot starts it.
        try:
            getattr(self.manager, "scheduling_service", None)
        except Exception:  # noqa: BLE001 — never blocks the ensure
            logger.warning(
                "[disk-watchdog] scheduling-service seam touch failed "
                "(the backstop retries next boot)", exc_info=True
            )
        from daemon.services.scheduling_service import SCHEDULER_SOURCE_TYPE

        condition = {
            "type": "metric",
            "metric": liveness.GAUGE_SUSTAINED,
            "op": "gte",
            "threshold": 1,
            "on_no_data": "closed",
        }
        config_json = {
            "agent": "ari",
            "message": (
                "Hourly disk-watchdog backstop: run disk_watchdog_status. "
                "If the sustained-breach verdict is firing and NO reclaim "
                "lane is in flight (check the anchors + the census), "
                "request disk_watchdog_run_now with the observed evidence. "
                "The watchdog service owns the two-sample decision — this "
                "schedule is a backstop, not the mechanism."
            ),
            "timezone": "UTC",
            "recurrence": "cron",
            "local_time": "",
            "instance_mode": "new_instance",
            "schedule": "0 * * * *",
            "condition": condition,
            # The SYSTEM IDENTITY — the upsert key (never the label).
            "system_key": BACKSTOP_SYSTEM_KEY,
        }
        # Idempotent by SYSTEM IDENTITY (C2 fix-round 2): the row's config
        # carries ``system_key`` and the upsert matches THAT — never the
        # human label. A rename (or a foreign row squatting the label)
        # can no longer shadow, duplicate, or hijack the backstop.
        existing = await asyncio.to_thread(self._find_system_row, repo)
        if existing is _SCAN_UNREADABLE:
            # M12: UNREADABLE is NOT "no backstop" — minting now could
            # produce TWO hourly rows. REFUSE to mint and SAY it.
            logger.error(
                "[disk-watchdog] backstop identity scan UNREADABLE — "
                "REFUSING to mint a second row (the existing backstop is "
                "presumed live)"
            )
            try:
                await self._alert_once(
                    key=("backstop_scan_unreadable",),
                    severity="critical",
                    state="firing",
                    text=(
                        "disk watchdog backstop identity scan FAILED — "
                        "refusing to mint (a second hourly row could fire); "
                        "the existing protected row (if any) is untouched. "
                        "Operator verification required."
                    ),
                    used_ratio=0.0,
                    avail_bytes=0,
                    payload={"action": "mint-refused-scan-unreadable"},
                    cfg=self.config,
                )
            except Exception:  # noqa: BLE001 — alerting is fail-open
                logger.exception(
                    "[disk-watchdog] scan-unreadable alert failed"
                )
            return self._backstop_source_id
        if existing is not None:
            # R3/W-5: adopt only after RE-ASSERTING + repairing the
            # canonical contract and RESETTING a stopped row (the boot
            # filter skips status=stopped — "ensured" must mean "fires").
            return await self._adopt_backstop_row(repo, existing, condition)

        label = BACKSTOP_LABEL
        squatter = await asyncio.to_thread(self._find_live_row, repo, label)
        if squatter is not None:
            # A live row owns our label but is NOT the backstop (no
            # system_key): mint under a distinct, deterministic label so
            # the two rows never share a name the operator cannot tell
            # apart. The squatter is reported, never adopted.
            logger.warning(
                "[disk-watchdog] label %r is held by a NON-backstop row "
                "(source_id=%s) — minting the backstop as %r (system "
                "identity is the config key, not the name)",
                label,
                getattr(squatter, "source_id", "?"),
                f"{label}-system",
            )
            label = f"{label}-system"

        row = await asyncio.to_thread(
            repo.create_source_config,
            SCHEDULER_SOURCE_TYPE,
            label,
            config_json,
            None,
            True,   # enabled
            True,   # autostart — boot filter honours status/enabled
            None,   # source_id (minted)
            True,   # system_owned — THE PROTECTION FLAG
        )
        self._backstop_source_id = getattr(row, "source_id", None)
        # W-5: the repository MINTS with status='stopped' and the boot
        # filter SKIPS stopped rows — reset to 'starting' FIRST so a
        # failed immediate start still fires on the next boot (durable).
        await self._reset_backstop_status(repo, self._backstop_source_id)
        started = False
        try:
            from daemon.services import scheduling_service

            started = await scheduling_service._rebuild_register_start(
                self._backstop_source_id, row
            )
            if not started:
                # W-5/ND-1: never a silent "ensured" — ONE alert helper
                # for BOTH paths (mint + adopt) and BOTH failure shapes.
                # INSIDE the try: the raise path cannot double-alert
                # (dedupe-masked before this fix).
                await self.alert_backstop_start_failed(
                    self._backstop_source_id, context="mint", error=None
                )
        except Exception as exc:  # noqa: BLE001 — durable via status reset
            logger.warning(
                "[disk-watchdog] backstop adapter start failed (durable: "
                "status=starting so the next boot starts it): %s",
                exc,
            )
            await self.alert_backstop_start_failed(
                self._backstop_source_id, context="mint", error=str(exc)
            )
        logger.info(
            "[disk-watchdog] backstop schedule ensured: label=%s "
            "source_id=%s (system_owned=True, condition=%s)",
            BACKSTOP_LABEL,
            self._backstop_source_id,
            condition,
        )
        return self._backstop_source_id

    async def alert_backstop_start_failed(
        self, source_id: str | None, *, context: str, error: str | None = None
    ) -> None:
        """ND-1: ONE alert for a backstop start failure — called from
        BOTH the mint and adopt paths and BOTH failure shapes (returned
        False, raised). A start failure is never log-only (rule 5)."""
        logger.warning(
            "[disk-watchdog] backstop start FAILED (context=%s, "
            "source_id=%s, error=%s) — alerting",
            context,
            source_id,
            error,
        )
        try:
            await self._alert_once(
                key=("backstop_start_failed",),
                severity="caution",
                state="firing",
                text=(
                    "disk watchdog backstop schedule is NOT running now "
                    f"(source_id={source_id}, context={context}) — the row "
                    "is reset to status='starting' so the next boot starts "
                    "it; the immediate start failed or was skipped. "
                    f"error={error}"
                ),
                used_ratio=0.0,
                avail_bytes=0,
                payload={
                    "source_id": source_id,
                    "context": context,
                    "error": error,
                    "durable": "status=starting, autostart=True",
                },
                cfg=self.config,
            )
        except Exception:  # noqa: BLE001 — alerting is fail-open
            logger.exception(
                "[disk-watchdog] backstop start-failure alert failed"
            )

    async def _reset_backstop_status(self, repo: Any, source_id: str | None) -> None:
        """W-5: persist a non-stopped status so the BOOT FILTER starts
        the row. The repository mints ``status='stopped'`` and the boot
        filter skips stopped rows — a failed immediate start would
        otherwise make "ensured" durable-false."""
        updater = getattr(repo, "update_source_status", None)
        if not callable(updater) or not source_id:
            return
        try:
            await asyncio.to_thread(updater, source_id, "starting")
        except Exception:  # noqa: BLE001 — repair is best-effort, LOUD
            logger.exception(
                "[disk-watchdog] backstop status RESET failed for %s — the "
                "boot filter may skip the row (operator attention required)",
                source_id,
            )

    async def _adopt_backstop_row(
        self, repo: Any, row: Any, condition: dict
    ) -> str | None:
        """R3/W-5: adopt ONLY a PROTECTED row after re-asserting the
        canonical contract.

        ``_find_system_row`` already requires ``system_owned is True`` (a
        POST-planted keyed row is never adopted). On adopt:
        * RE-ASSERT schedule/agent/condition/timezone/enabled/autostart
          via the daemon-internal write path (repair, NAMING the drift);
        * RESET a stopped row to 'starting' and START it — the boot
          filter skips status=stopped rows, so "ensured" must mean "will
          actually fire", not merely "a row exists".

        Identity stays the ID/system_key; no name-match.
        """
        source_id = getattr(row, "source_id", None)
        cfg = dict(getattr(row, "config", None) or {})
        expected = {
            "agent": "ari",
            "recurrence": "cron",
            "schedule": "0 * * * *",
            "timezone": "UTC",
            "system_key": BACKSTOP_SYSTEM_KEY,
            "condition": condition,
        }
        drift = [key for key, want in expected.items() if cfg.get(key) != want]
        if getattr(row, "enabled", None) is not True:
            drift.append("enabled")
        if getattr(row, "autostart", None) is not True:
            drift.append("autostart")
        stopped = getattr(row, "status", None) in (None, "stopped")
        if drift:
            logger.warning(
                "[disk-watchdog] backstop row %s DRIFT (%s) — REPAIRING via "
                "the daemon-internal write path",
                source_id,
                ", ".join(drift),
            )
            updater = getattr(repo, "update_source_config", None)
            if callable(updater):
                try:
                    repaired = await asyncio.to_thread(
                        updater,
                        source_id=source_id,
                        source_type=getattr(row, "source_type", "scheduler"),
                        name=getattr(row, "name", BACKSTOP_LABEL),
                        config={**cfg, **expected},
                        enabled=True,
                        autostart=True,
                    )
                    if repaired is not None:
                        row = repaired
                except Exception:  # noqa: BLE001 — repair failure is LOUD
                    logger.exception(
                        "[disk-watchdog] backstop DRIFT REPAIR FAILED for %s "
                        "(drift=%s) — the protected row remains non-canonical; "
                        "operator attention required",
                        source_id,
                        ", ".join(drift),
                    )
            else:
                logger.warning(
                    "[disk-watchdog] backstop DRIFT (%s) on %s cannot be "
                    "repaired (repository has no update path) — OPERATOR "
                    "ATTENTION REQUIRED",
                    ", ".join(drift),
                    source_id,
                )
        if stopped or drift:
            await self._reset_backstop_status(repo, source_id)
            try:
                from daemon.services import scheduling_service

                started = await scheduling_service._rebuild_register_start(
                    source_id, row
                )
                if not started:
                    logger.warning(
                        "[disk-watchdog] adopted backstop not started NOW — "
                        "row reset to status=starting (durable: the next "
                        "boot starts it)"
                    )
                    await self.alert_backstop_start_failed(
                        source_id, context="adopt", error=None
                    )
            except Exception as exc:  # noqa: BLE001 — durable via status
                logger.warning(
                    "[disk-watchdog] adopted backstop start failed (durable: "
                    "status=starting so the next boot starts it): %s",
                    exc,
                )
                await self.alert_backstop_start_failed(
                    source_id, context="adopt", error=str(exc)
                )
        self._backstop_source_id = source_id
        return source_id

    def _find_system_row(self, repo: Any) -> Any | None:
        """The LIVE backstop row by SYSTEM IDENTITY (config ``system_key``).

        C2: identity is the config key, NEVER the human label — a rename
        (or a foreign row squatting the label) must not be able to
        shadow, duplicate, or hijack the protected backstop.
        """
        try:
            page_size = 200
            offset = 0
            while True:
                page = list(
                    repo.list_source_configs(None, None, page_size, offset)
                    or []
                )
                for row in page:
                    config = getattr(row, "config", None) or {}
                    if not isinstance(config, dict):
                        continue
                    if config.get("system_key") != BACKSTOP_SYSTEM_KEY:
                        continue
                    if getattr(row, "status", None) in (None, "cancelled"):
                        continue
                    # R3: identity ALSO requires the PROTECTION FLAG — a
                    # POST-planted keyed row (system_owned != True) must
                    # NEVER be adopted as the protected backstop.
                    if getattr(row, "system_owned", None) is not True:
                        continue
                    return row
                if len(page) != page_size:
                    return None
                offset += page_size
        except Exception as exc:  # noqa: BLE001 — M12: UNREADABLE ≠ absent
            logger.warning(
                "[disk-watchdog] backstop system-key scan failed (%s) — "
                "UNREADABLE (mint must refuse; never treat as absent)",
                exc,
            )
            return _SCAN_UNREADABLE

    def _find_live_row(self, repo: Any, label: str) -> Any | None:
        """The live row owning ``label`` (the namespace scan, paged).

        USED ONLY to detect a LABEL SQUATTER before minting (C2) — the
        backstop identity itself is ``_find_system_row``.
        """
        try:
            page_size = 200
            offset = 0
            while True:
                page = list(
                    repo.list_source_configs(None, None, page_size, offset)
                    or []
                )
                for row in page:
                    if getattr(row, "name", None) == label and getattr(
                        row, "status", None
                    ) not in (None, "cancelled"):
                        return row
                if len(page) != page_size:
                    return None
                offset += page_size
        except Exception as exc:  # noqa: BLE001 — an unreadable namespace
            # degrades to "not found" for the UPSERT only; the row-write
            # below is still unique-by-luck-safe (a duplicate label is a
            # warning, not a fork of the mechanism)
            logger.warning(
                "[disk-watchdog] backstop label scan failed (%s) — "
                "treating as absent",
                exc,
            )
            return None

    # ── alerts helper ───────────────────────────────────────────────────

    async def _alert_once(
        self, *, key: tuple, severity: str, state: str, text: str,
        used_ratio: float, avail_bytes: int, payload: dict,
        cfg: WatchdogConfig,
    ) -> None:
        """Emit an alert with a bounded PER-KEY dedupe (repeated
        identical refusals alert once per key per ``REFUSAL_DEDUPE_S``).

        A single key slot (the old shape) let alternating keys alert on
        every tick — each key now owns its own timestamp, and the map
        is capped at ``ALERT_DEDUPE_CAP`` (oldest dropped first).
        """
        import time as _time

        now = _time.time()
        last_at = self._alert_last_at.get(key)
        if last_at is not None and (now - last_at) < REFUSAL_DEDUPE_S:
            return
        self._alert_last_at[key] = now
        if len(self._alert_last_at) > ALERT_DEDUPE_CAP:
            for stale_key in sorted(
                self._alert_last_at,
                key=self._alert_last_at.get,  # type: ignore[arg-type]
            )[: len(self._alert_last_at) - ALERT_DEDUPE_CAP]:
                self._alert_last_at.pop(stale_key, None)
        await self.alerter.emit(
            severity=severity,
            state=state,
            text=text,
            used_ratio=used_ratio,
            avail_bytes=avail_bytes,
            payload=payload,
            cfg=cfg,
        )

    # ── views ───────────────────────────────────────────────────────────

    def _sample_view(self, sample: Sample | None) -> dict | None:
        if sample is None:
            return None
        return {
            "mount": sample.mount,
            "ts": sample.ts,
            "size_bytes": sample.size_bytes,
            "used_bytes": sample.used_bytes,
            "avail_bytes": sample.avail_bytes,
            "used_ratio": sample.used_ratio,
        }

    def _verdict_view(self, verdict: ReclaimVerdict | None) -> dict | None:
        if verdict is None:
            return None
        return {
            "sustained": verdict.sustained,
            "ratio_breach": verdict.ratio_breach,
            "avail_breach": verdict.avail_breach,
            "relay": verdict.relay,
            "used_ratio": verdict.used_ratio,
            "avail_bytes": verdict.avail_bytes,
            "reason": verdict.reason,
            "config_valid": verdict.config_valid,
            "authorised": verdict.authorised,
            "issued_at_epoch": verdict.issued_at_epoch,
        }

    def _watchers_view(self) -> dict:
        try:
            rows = storage.active_watchers(self.engine)
            return {"active": len(rows)}
        except Exception:  # noqa: BLE001
            return {"active": 0, "error": "roster read failed"}
