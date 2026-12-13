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
import logging
import os
import threading
from typing import Any

from . import liveness, storage
from .actuation import Actuator
from .alerts import Alerter
from .config import WatchdogConfig, resolve_watchdog_config
from .evaluator import Evaluator, ReclaimVerdict
from .fences import Fences
from .sampler import DiskSampler, Sample

logger = logging.getLogger(__name__)

#: The arm env (default ON — the service is critical; disabling
#: requires an operator restart).
ARM_ENV = "ENSEMBLE_DISK_WATCHDOG_ENABLED"

#: The backstop schedule label (idempotent upsert key).
BACKSTOP_LABEL = "disk-watchdog-backstop"

#: Refusal-report dedupe window (seconds) — a REPEATED identical
#: refusal (rule 6 / census-UNKNOWN) alerts at most once per window
#: (rule 5 says REPORT, never silence — not "spam every tick").
REFUSAL_DEDUPE_S = 1800.0

#: The dedupe map bound (per-KEY last-alert timestamps; the oldest
#: entries drop first — bounded memory, fix-round 1).
ALERT_DEDUPE_CAP = 32

_SERVICE: "DiskWatchdogService | None" = None
_SERVICE_LOCK = threading.Lock()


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
            up=True,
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
        return await self.status()

    async def disarm(self) -> dict:
        """Stop/join the sampler thread; publish up=0."""
        thread = self.sampler.stop()
        liveness.publish(
            up=False,
            last_sample_age_s=self.sampler.last_sample_age_seconds(),
            sustained=False,
        )
        return {"stopped": True, "thread_joined": thread is not None}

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
        try:
            samples = self.sampler.ring_snapshot()
            verdict = self.evaluator.evaluate(samples)
        except Exception:  # noqa: BLE001 — the evaluator never kills the tick
            logger.warning(
                "[disk-watchdog] evaluation failed on tick", exc_info=True
            )
            return
        try:
            liveness.publish(
                up=self.sampler.running,
                last_sample_age_s=self.sampler.last_sample_age_seconds(),
                sustained=bool(verdict.sustained),
            )
        except Exception:  # noqa: BLE001 — liveness is advisory
            pass
        if verdict.sustained:
            self._schedule_follow_through(verdict, reason="scheduled tick")

    def _schedule_follow_through(
        self, verdict: ReclaimVerdict, *, reason: str
    ) -> None:
        """Hand the async follow-through to the daemon loop (or run it
        on our own thread in a fresh loop)."""
        coro = self.follow_through(verdict, reason=reason)
        loop = self.loop
        if loop is not None and loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, loop)
        else:
            try:
                asyncio.run(coro)
            except Exception:  # noqa: BLE001 — contained, logged
                logger.warning(
                    "[disk-watchdog] follow-through failed (thread loop)",
                    exc_info=True,
                )

    async def follow_through(
        self, verdict: ReclaimVerdict, *, reason: str = ""
    ) -> dict:
        """The async half of a sustained verdict: fences → dispatch →
        alerts (rule 5: report, never silence)."""
        outcome: dict = {"sustained": True, "reason": reason}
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
        # is burned inside).
        result = self.actuator.dispatch_reclaim_lane(verdict, reason=reason)
        outcome["dispatched"] = result.dispatched
        if result.dispatched:
            await self.alerter.emit(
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
        # Fresh sample (sync, cheap — on the CALLER's thread via to_thread
        # is unnecessary: statvfs is microseconds).
        sample = self.sampler.tick()
        samples = self.sampler.ring_snapshot()
        verdict = self.evaluator.evaluate(samples)
        liveness.publish(
            up=self.sampler.running,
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
            anchors.append(
                {
                    "kind": kind,
                    "admissible": ok,
                    "next_allowed_at": next_allowed,
                    **view,
                }
            )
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
        Idempotent by label: a live row with this label is adopted
        (never duplicated); only a cancelled row lets a fresh one be
        minted.
        """
        repo = getattr(self.manager, "_source_repository", None)
        if repo is None:
            logger.warning(
                "[disk-watchdog] no source repository — backstop schedule "
                "not ensured"
            )
            return None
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
        }
        # Idempotent by label: adopt the live row, never duplicate.
        existing = await asyncio.to_thread(
            self._find_live_row, repo, BACKSTOP_LABEL
        )
        if existing is not None:
            self._backstop_source_id = getattr(existing, "source_id", None)
            return self._backstop_source_id

        row = await asyncio.to_thread(
            repo.create_source_config,
            SCHEDULER_SOURCE_TYPE,
            BACKSTOP_LABEL,
            config_json,
            None,
            True,   # enabled
            True,   # autostart — boot filter honours status/enabled
            None,   # source_id (minted)
            True,   # system_owned — THE PROTECTION FLAG
        )
        self._backstop_source_id = getattr(row, "source_id", None)
        # Best-effort immediate start (the adapter otherwise starts on
        # the next boot — autostart=True).
        try:
            from daemon.services import scheduling_service

            started = await scheduling_service._rebuild_register_start(
                self._backstop_source_id, row
            )
            if not started:
                logger.info(
                    "[disk-watchdog] backstop adapter not started now — "
                    "fires on next boot"
                )
        except Exception as exc:  # noqa: BLE001 — row persists; fires on boot
            logger.warning(
                "[disk-watchdog] backstop adapter start failed (fires on "
                "next boot): %s",
                exc,
            )
        logger.info(
            "[disk-watchdog] backstop schedule ensured: label=%s "
            "source_id=%s (system_owned=True, condition=%s)",
            BACKSTOP_LABEL,
            self._backstop_source_id,
            condition,
        )
        return self._backstop_source_id

    def _find_live_row(self, repo: Any, label: str) -> Any | None:
        """The live row owning ``label`` (the namespace scan, paged)."""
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
