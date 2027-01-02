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
takes — the CLI detector is suppress-only). disk-cleanup-v2 splits the
request paths by MODE (design §2): ``manual`` bypasses rule 6 and the
spacing/backoff gates, ``timer`` obeys them, ``auto-critical`` (the
metric event at >= 95%) bypasses rule 6 only, and the one-lane census
(rule 3) binds in EVERY mode. A manual request at a non-breaching
level is authorised by an OPERATOR OVERRIDE — a verdict the evaluator
mints (the evaluator stays the only authoriser) and the receipt says
so (``authorised_by``).

Module-global arm state backs ``get_disk_watchdog()`` — ``None`` until
armed; import-safe; no thread/IO at import.
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Callable

from . import lane_state, liveness, stage_tree_leg, storage
from .actuation import ANCHOR_KINDS, Actuator
from .alerts import Alerter, STALE_GAP_FACTOR
from .config import WatchdogConfig, resolve_watchdog_config
from .evaluator import KIND_STAGE_TREE, Evaluator, ReclaimVerdict
from .fences import (
    LANE_STALL_S,
    LANE_WINDOW_S,
    POST_VOID_BACKOFF_S,
    Fences,
    extract_kind_token,
)
from .sampler import DiskSampler, Sample

#: The kinds the settle's dispatch-ledger fallback searches when the
#: watchdog's own anchor row is absent: EXACTLY the actuation anchor
#: vocabulary (``ANCHOR_KINDS`` = the kinds the actuator can dispatch).
#: A lane dispatched by another writer (front door, another Ari, a
#: system wake) carries one of these tokens on its commission's final
#: line and becomes discoverable for credence.
_SETTLE_LEDGER_KINDS: tuple[str, ...] = tuple(ANCHOR_KINDS)

#: MEMBER #1 of the code-owned SYSTEM SCHEDULE registry — the disk
#: cleanup backstop's definition (its label, system key, condition and
#: payload are DEFINED in the registry; this module only owns the
#: SERVICE that backs it and the ALERTING path). The import is at module
#: level on purpose: the registry is import-safe (it resolves its
#: owner's gauge name lazily) and the registry must never be a SECOND
#: truth beside this service.
from daemon.services.system_schedules.registry import (
    DISK_WATCHDOG_BACKSTOP as _SYSTEM_SCHEDULE_MEMBER,
)
from daemon.services.system_schedules.seeder import (
    ACTION_REFUSED_UNREADABLE as _SEEDER_ACTION_REFUSED_UNREADABLE,
)
from daemon.services.system_schedules.seeder import (
    SCAN_UNREADABLE as _SEEDER_SCAN_UNREADABLE,
)
from daemon.services.system_schedules.seeder import (
    ensure_system_schedule as _ensure_system_schedule,
)
from daemon.services.system_schedules.seeder import (
    find_label_holder as _find_label_holder,
)
from daemon.services.system_schedules.seeder import (
    find_system_row as _find_system_row_by_key,
)
from daemon.services.system_schedules.seeder import (
    reset_seeded_status as _seed_reset_status,
)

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
#:
#: MEMBER #1 of the code-owned SYSTEM SCHEDULE registry
#: (``daemon.services.system_schedules.registry``): the label and the
#: system key are DEFINED there — this module reads them from the
#: registry (ONE truth; the registry never restates the row's shape).
BACKSTOP_LABEL = _SYSTEM_SCHEDULE_MEMBER.label

#: The backstop's SYSTEM IDENTITY (C2 fix-round 2). Stored in the row's
#: config as ``system_key``; the idempotent upsert matches THIS, never the
#: human label — a rename cannot shadow or duplicate the protected row.
BACKSTOP_SYSTEM_KEY = _SYSTEM_SCHEDULE_MEMBER.key

#: Refusal-report dedupe window (seconds) — a REPEATED identical
#: refusal (rule 6 / census-UNKNOWN) alerts at most once per window
#: (rule 5 says REPORT, never silence — not "spam every tick").
REFUSAL_DEDUPE_S = 1800.0

#: The critical human alert's DURABLE 6 h limit (design §7). The
#: authoritative constant lives in ``human_alert.ALERT_INTERVAL_S``; this
#: mirror is the fallback for the status view when that module is not
#: importable yet (it is read lazily — one truth, no drift).
CRITICAL_NOTICE_INTERVAL_S = 21600.0

#: The dedupe map bound (per-KEY last-alert timestamps; the oldest
#: entries drop first — bounded memory, fix-round 1).
ALERT_DEDUPE_CAP = 32

#: The (path -> verdict) notice ledger bound for the stage-tree
#: refusals (FIX-1a) — the oldest entries drop first.
STAGE_TREE_NOTICE_CAP = 64

#: disk-watchdog v2.1 requirement C — the ROOM RELAY's state keys. The
#: room hears a ``(room_key, room_state)`` CHANGE (the gate itself lives
#: in ``alerts.Alerter``); the alert ROW, the anomaly ledger and the
#: watcher fan-out keep recording EVERY emission. A site passes
#: ``room_key`` + ``room_state`` (the thing that makes the state CHANGE
#: — a reason text, a lane ref, a findings hash); the health/failure
#: sites share ``health`` and let the text be the token.
ROOM_KEY_HEALTH = "health"
ROOM_KEY_REFUSAL = "refusal"
ROOM_KEY_DISPATCH = "dispatch"
ROOM_KEY_SETTLED = "settled"
ROOM_KEY_DISPATCH_REFUSED = "dispatch_refused"
ROOM_KEY_CRITICAL_NOTICE = "critical_notice"
ROOM_KEY_DELETED_OPEN = "deleted_open"
ROOM_KEY_OWNER_TAP = "owner_tap"
ROOM_KEY_VERDICT = "verdict"

#: C1 — bounded wait when the follow-through is handed to the daemon
#: loop. The sampler thread WAITS so a dispatch failure cannot vanish.
FOLLOW_THROUGH_TIMEOUT_S = 60.0

#: W-3 — bounded drain of on-loop hand-off tasks at disarm (they are
#: TRACKED; a still-pending task is reported, never silently dropped).
HANDOFF_DRAIN_TIMEOUT_S = 10.0

#: W7 — a tick gap above this multiple of the interval is a STALL (the
#: watchdog was blind; say so rather than silently resume).  The FACTOR
#: itself now lives in ``.alerts`` — that module owns the measurement
#: vocabulary (the staleness bound, the age fragments) — and it is
#: RE-EXPORTED here for the callers that import it from this module.
#: ONE definition, no drift: a second threshold for the same notion of
#: staleness would be a drift magnet.

#: S1 — sample retention (days) and the prune cadence (ticks). At the
#: default 60 s interval 1440 ticks ≈ one prune per day.
SAMPLE_RETENTION_DAYS = 7
SAMPLE_PRUNE_EVERY_TICKS = 1440

_SERVICE: "DiskWatchdogService | None" = None
_SERVICE_LOCK = threading.Lock()

#: M12: the identity scan could not be READ — distinct from "not found".
#: ``ensure_backstop_schedule`` must REFUSE to mint on this (a second
#: hourly row could fire), the same UNKNOWN⇒refuse posture the census uses.
#: The sentinel is the SEEDER's (ONE object — the generic seeder and this
#: service compare the same value).
_SCAN_UNREADABLE: object = _SEEDER_SCAN_UNREADABLE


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


def _owner_tap_room_state(entries: list, notices_sent: list, unattributed: list) -> str:
    """The owner-tap emission's ROOM state token (v2.1 requirement C).

    sha1 over the sorted ``path:outcome`` finding pairs plus the
    entry / notice / unattributed counts: identical findings scan after
    scan yield the identical token (the room suppresses them); a new
    entry or a sent notice changes it (the room posts).
    """
    pairs = sorted(
        f"{str(entry.get('path', '') or '')}:{str(entry.get('outcome', '') or '')}"
        for entry in entries
        if isinstance(entry, dict)
    )
    counts = f"{len(entries)}/{len(notices_sent)}/{len(unattributed)}"
    return hashlib.sha1(
        ("|".join(pairs) + "#" + counts).encode("utf-8")
    ).hexdigest()


def _sample_stamp(sample: Any) -> str | None:
    """The sample's OWN absolute stamp (its naive-UTC ISO-8601 ``ts``).

    THE SOURCE OF THE AGE: a reading's age is derived from the reading's
    ABSOLUTE stamp, never from a pre-computed age (an age describes the
    moment it was taken, not the moment it is read).  ``None`` when the
    sample carries no stamp — the absence stays absent (the alerter
    then renders the explicit unknown-age fragment, never a bare
    number).
    """
    ts = getattr(sample, "ts", None)
    if not ts:
        return None
    return str(ts)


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
        skill_head_guard_required: bool = True,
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
            # FIX-2: expose the cached stage-tree census to the dispatch path.
            stage_tree_census_provider=lambda: getattr(
                self, "_last_stage_tree_census", None
            ),
            # G4: a PAUSED job queue never consumes a rule-6 window.
            queue_paused_probe=self._queue_paused,
            skill_head_guard_required=skill_head_guard_required,
        )
        self.alerter = alerter or Alerter(engine, manager=manager)
        self._ensure_backstop = ensure_backstop
        # THE SERVICE'S WALL CLOCK — the "now" the service derives a
        # reading's AGE from (the age is derived AT RENDER TIME from the
        # reading's ABSOLUTE stamp).  It is the same source the alerter's
        # default clock uses, so the two renderings of ONE reading agree;
        # it is a separate attribute so a test can pin it.
        self._clock: Callable[[], float] = time.time
        self._backstop_source_id: str | None = None
        # Per-KEY last-alert timestamps (fix-round 1): a single key slot
        # let alternating refusal keys alert on EVERY tick. A bounded
        # dict dedupes each key independently and drops the oldest when
        # the cap is reached.
        self._alert_last_at: dict[tuple, float] = {}
        self._armed_at: str | None = None
        # disk-watchdog v2.1: the last verdict LEVEL the SCHEDULED tick
        # observed ("none" | "cap" | "critical" | "below-cap"; None until
        # the first evaluation) — the verdict-level transition emission
        # (``_maybe_alert_level_transition``) fires on a CHANGE only.
        self._last_alert_level: str | None = None
        # R10: the last deleted-but-open scan dict (None until the first
        # scan) — the ``status()["deleted_open"]`` field.
        self._last_deleted_open: dict | None = None
        # W1/M15: the manual-tick mute is the ``_MANUAL_TICK`` CONTEXT
        # variable — set only in run_now's own context (propagated into
        # its to_thread worker). A scheduled tick has its own context and
        # is NEVER muted (pre-fix, a plain bool permanently dropped it).
        # W-3: on-loop hand-off tasks — TRACKED so ``disarm`` drains them
        # and a failure can be escalated to an ALERT (never log-only).
        self._onloop_tasks: set = set()
        # M3a: last stage-tree census result (for status() view).
        self._last_stage_tree_census: Any = None
        # FIX-1a: the (path -> verdict) NOTICE ledger for the class
        # members the close gate KEPT or REFUSED — a notice fires ONCE
        # per (path, verdict); a verdict CHANGE re-notices.
        self._stage_tree_noticed: dict[str, str] = {}
        # FIX-1a: the DISABLED-census notice fired once (at arm).
        self._stage_tree_disabled_noticed: bool = False
        # M4: last backstop health state (for recovery notice).
        self._backstop_health_state: str | None = None

    # ── lifecycle ───────────────────────────────────────────────────────

    async def arm(self) -> dict:
        """Arm at lifespan startup: preload, start the thread, backstop,
        publish up=1. Fail-soft: a degraded arm still runs the sampler
        (the NEUTRAL posture holds via the invalid config)."""
        self._armed_at = storage.now_iso()
        # FIX-1a: the stage-tree census' own state at arm time — an unset
        # managed key means the census is DISABLED. ONE caution notice
        # says so (here, not per tick).
        self._notice_stage_tree_disabled()
        # REGISTER the whole liveness surface EAGERLY (the three gauges +
        # the sample counter): the metrics query door reads the substrate
        # registry, so a metric that is only registered on the first
        # publish is invisible until the first tick. Queryable from boot.
        try:
            liveness.register_metrics()
        except Exception:  # noqa: BLE001 — liveness is advisory here
            logger.warning(
                "[disk-watchdog] liveness metric registration failed",
                exc_info=True,
            )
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
                used_ratio=None,
                avail_bytes=None,
                payload={
                    "mount": self.config.mount,
                    "last_error": getattr(self.sampler, "last_error", ""),
                },
                cfg=self.config,
                room_key=ROOM_KEY_HEALTH,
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

    def _stage_tree_census(self):
        """Run the stage-tree census (never raises). Emits ONE caution
        notice per disabled/failed read (never silent).

        DEFAULT INERT (FIX-1a): the managed key
        ``limits.disk_watchdog_stage_tree_repo`` is UNSET => the census is
        DISABLED — nothing is counted, work stays false, and ONE caution
        notice says so — UNLESS the explicit env tier
        ``ENSEMBLE_STAGE_TREE_REPO`` is set, in which case the census
        runs against that value. The census is never pointed at an
        implicit repo (an unset key is not a licence to census whatever
        the cwd holds); the env tier is EXPLICIT, not implicit, so the
        .git cwd walk-up stays OFF through this path.

        THE COUNT IS DRAIN-SAFE: it is the close gate's own
        RETIRE-eligible set (never the age alone). A member the gate
        KEEPs or REFUSes is RECORDED and raised as a NOTICE — once per
        (path, verdict), never per tick.
        """
        from .stage_tree_census import StageTreeCensus, census_stage_trees

        repo = str(getattr(self.config, "stage_tree_repo", "") or "")
        if not repo:
            # The managed key is unset: consult the EXPLICIT env tier
            # (ENSEMBLE_STAGE_TREE_REPO) before declaring DISABLED. The
            # env tier is an explicit operator setting, not an implicit
            # repo — the cwd walk-up stays OFF through this path.
            env_repo = str(os.environ.get("ENSEMBLE_STAGE_TREE_REPO") or "").strip()
            if env_repo:
                try:
                    res = census_stage_trees(repo_root=env_repo)
                except Exception as exc:  # noqa: BLE001
                    res = StageTreeCensus(
                        count=0, members=(), error=str(exc), enabled=False
                    )
            else:
                res = StageTreeCensus(
                    count=0,
                    members=(),
                    error=(
                        "stage-tree-repo-unset(the census is DISABLED — "
                        "limits.disk_watchdog_stage_tree_repo is unset)"
                    ),
                    enabled=False,
                )
        else:
            try:
                res = census_stage_trees(repo_root=repo)
            except Exception as exc:  # noqa: BLE001
                res = StageTreeCensus(
                    count=0, members=(), error=str(exc), enabled=False
                )
        self._last_stage_tree_census = res
        if getattr(res, "error", None) and getattr(res, "enabled", True):
            # A census that was ENABLED and FAILED. The DISABLED case
            # (the managed key unset) says itself ONCE at arm time — it
            # is a config state, not a per-tick read failure.
            try:
                measured_ratio, measured_avail, sampled_at = (
                    self._current_reading()
                )
                self._hand_off(
                    self._alert_once(
                        key=("stage_tree_census", str(res.error)),
                        severity="caution",
                        state="firing",
                        text=(
                            "disk-watchdog stage-tree census "
                            + (
                                "disabled: "
                                if not getattr(res, "enabled", True)
                                else "unavailable: "
                            )
                            + f"{res.error} (count=0, never silent)"
                        ),
                        used_ratio=measured_ratio,
                        avail_bytes=measured_avail,
                        sampled_at=sampled_at,
                        payload={"error": str(res.error)},
                        cfg=self.config,
                        room_key=None,
                    )
                )
            except Exception:  # noqa: BLE001
                logger.warning(
                    "[disk-watchdog] stage-tree census caution notice failed",
                    exc_info=True,
                )
        eligibility_error = str(getattr(res, "eligibility_error", "") or "")
        if eligibility_error:
            # The gate's verdict was unavailable: the count is 0 (fail
            # closed) and the notice says so — never a silent zero.
            try:
                measured_ratio, measured_avail, sampled_at = (
                    self._current_reading()
                )
                self._hand_off(
                    self._alert_once(
                        key=("stage_tree_eligibility", eligibility_error),
                        severity="caution",
                        state="firing",
                        text=(
                            "disk-watchdog stage-tree eligibility unavailable: "
                            f"{eligibility_error} (no tree is drainable until "
                            "the close gate's verdict lands — fail closed)"
                        ),
                        used_ratio=measured_ratio,
                        avail_bytes=measured_avail,
                        sampled_at=sampled_at,
                        payload={"error": eligibility_error},
                        cfg=self.config,
                        room_key=None,
                    )
                )
            except Exception:  # noqa: BLE001
                logger.warning(
                    "[disk-watchdog] stage-tree eligibility notice failed",
                    exc_info=True,
                )
        self._notice_stage_tree_refusals(res)
        return res

    def _notice_stage_tree_disabled(self) -> None:
        """The DISABLED-census notice — ONCE (at arm), never per tick.

        ``limits.disk_watchdog_stage_tree_repo`` UNSET means the census
        is DISABLED: nothing is counted, work stays false. That is a
        CONFIG state, so it is said ONCE — the per-tick path stays
        silent about it (the status view carries it).
        """
        if str(getattr(self.config, "stage_tree_repo", "") or ""):
            return
        if str(os.environ.get("ENSEMBLE_STAGE_TREE_REPO") or "").strip():
            return
        if self._stage_tree_disabled_noticed:
            return
        self._stage_tree_disabled_noticed = True
        try:
            self._hand_off(
                self._alert_once(
                    key=("stage_tree_census_disabled",),
                    severity="caution",
                    state="firing",
                    text=(
                        "disk-watchdog stage-tree census DISABLED — "
                        "limits.disk_watchdog_stage_tree_repo is unset, so "
                        "no stage tree is counted and no stage-tree work is "
                        "ever due (count=0, work_due=false; the default is "
                        "inert, never silent)"
                    ),
                    used_ratio=None,
                    avail_bytes=None,
                    payload={"error": "stage-tree-repo-unset(disabled)"},
                    cfg=self.config,
                    room_key=None,
                )
            )
        except Exception:  # noqa: BLE001 — a notice failure is never fatal
            logger.warning(
                "[disk-watchdog] stage-tree disabled notice failed",
                exc_info=True,
            )

    def _notice_stage_tree_refusals(self, res: Any) -> None:
        """Raise the RECORDED refusals as notices — once per (path, verdict).

        A class member the close gate KEPT or REFUSED is never counted as
        drainable; it is RECORDED (path, HEAD-commit age, verdict, the
        gate's reason) and said ONCE per (path, verdict). A VERDICT
        CHANGE re-notices (the tree's state changed — that is news); an
        unchanged verdict NEVER re-notices (never per tick).
        """
        records = list(getattr(res, "refused", ()) or ())
        if not records:
            return
        for record in records:
            path = str(getattr(record, "path", "") or "")
            verdict = str(getattr(record, "verdict", "") or "")
            if not path or not verdict:
                continue
            seen = self._stage_tree_noticed.get(path)
            if seen == verdict:
                continue
            self._stage_tree_noticed[path] = verdict
            if len(self._stage_tree_noticed) > STAGE_TREE_NOTICE_CAP:
                for stale_path in sorted(
                    self._stage_tree_noticed,
                    key=self._stage_tree_noticed.get,  # type: ignore[arg-type]
                )[: len(self._stage_tree_noticed) - STAGE_TREE_NOTICE_CAP]:
                    self._stage_tree_noticed.pop(stale_path, None)
            try:
                measured_ratio, measured_avail, sampled_at = (
                    self._current_reading()
                )
                self._hand_off(
                    self._alert_once(
                        key=("stage_tree_not_drainable", path, verdict),
                        severity="caution",
                        state="firing",
                        text=(
                            f"stage tree NOT drainable ({verdict}): {path} "
                            f"(head-commit age "
                            f"{float(getattr(record, 'commit_age_h', 0.0) or 0.0):.1f}h) "
                            f"— the close gate's own reason: "
                            f"{getattr(record, 'reason', '') or '-'}. It is "
                            "RECORDED, never counted as work due; the lane "
                            "will not retry it every hour."
                        ),
                        used_ratio=measured_ratio,
                        avail_bytes=measured_avail,
                        sampled_at=sampled_at,
                        payload={
                            "path": path,
                            "verdict": verdict,
                            "reason": str(getattr(record, "reason", "") or ""),
                            "commit_age_h": float(
                                getattr(record, "commit_age_h", 0.0) or 0.0
                            ),
                        },
                        cfg=self.config,
                        room_key=None,
                    )
                )
            except Exception:  # noqa: BLE001 — a notice failure is never fatal
                logger.warning(
                    "[disk-watchdog] stage-tree refusal notice failed",
                    exc_info=True,
                )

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
            measured_ratio, measured_avail, sampled_at = (
                self._current_reading()
            )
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
                    used_ratio=measured_ratio,
                    avail_bytes=measured_avail,
                    sampled_at=sampled_at,
                    payload={"mount": self.config.mount},
                    cfg=self.config,
                    room_key=ROOM_KEY_HEALTH,
                )
            )
            return
        # disk-watchdog v2.1: the verdict LEVEL transition (none → cap →
        # critical → back) reaches the room on the CHANGE only — right
        # after a successful evaluate, before the follow-through.
        self._maybe_alert_level_transition(verdict)
        try:
            census_res = self._stage_tree_census()
            # THE DRAIN-SAFE COUNT (FIX-1a): the close gate's own
            # RETIRE-eligible set — never the age alone. A member the gate
            # KEEPs or REFUSEs is RECORDED (and noticed), never counted:
            # so a class member that cannot be closed never keeps the
            # work-due gauge high (the perpetual-wake livelock).
            drainable_count = int(getattr(census_res, "count", 0) or 0)
            work_due = bool(verdict.sustained) or drainable_count >= 1
            liveness.publish(
                up=bool(
                    self.sampler.running
                    and self.sampler.last_sample is not None
                ),
                last_sample_age_s=self.sampler.last_sample_age_seconds(),
                sustained=bool(verdict.sustained),
                aged_stage_trees=drainable_count,
                work_due=work_due,
            )
        except Exception:  # noqa: BLE001 — liveness is advisory, never silent
            logger.warning(
                "[disk-watchdog] liveness publish failed", exc_info=True
            )
        # W7: a long gap since the PREVIOUS tick means the sampler stalled
        # (thread starvation, DB lock) — the watchdog must SAY so.
        self._maybe_alert_stale_sample()
        if verdict.sustained or verdict.critical or not verdict.config_valid:
            # C3: the DEGRADED alert is emitted through the SAME follow-
            # through (its first branch), independent of ``sustained`` —
            # a degraded config is not a breach, but it must still be
            # SAID (rule 5). Before this fix the degraded emitter was
            # unreachable dead code.
            # disk-cleanup-v2 §2: the CRITICAL leg (>= relay ratio,
            # sustained over its own window) is INDEPENDENT of the cap
            # leg — it dispatches under ``auto-critical`` (rule 6
            # bypassed; spacing/backoff + census still bind).
            mode = "auto-critical" if verdict.critical else "auto"
            self._schedule_follow_through(
                verdict, reason="scheduled tick", mode=mode
            )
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
        measured_ratio, measured_avail, sampled_at = (
            self._current_reading()
        )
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
                used_ratio=measured_ratio,
                avail_bytes=measured_avail,
                sampled_at=sampled_at,
                payload={
                    "lane_ref": lane_ref,
                    "anchor_id": getattr(anchor, "id", None),
                    "detail": detail,
                },
                cfg=self.config,
                room_key=ROOM_KEY_HEALTH,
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

    def _read_lane_task_result(self, lane_ref: str) -> tuple[str | None, str]:
        """The lane's ``Task.result`` — the turn's last assistant TEXT.

        Returns ``(content, detail)``: ``content`` is ``None`` when the
        result cannot be read (UNKNOWN — the settle records
        ``"unknown"`` and fails closed toward the backoff).

        The manager's own task repository is the FIRST reader; the
        in-process session read is the FALLBACK (the same shape
        ``_lane_error_text`` already uses — K4(a): the daemon's own
        engine, no DSN, no subprocess).
        """
        repo = getattr(self.manager, "_task_repo", None)
        getter = getattr(repo, "get_by_work_id", None)
        if callable(getter):
            try:
                row = getter(lane_ref)
            except Exception:  # noqa: BLE001 — UNKNOWN, never "fine"
                logger.warning(
                    "[disk-watchdog] task repository read FAILED for %s",
                    lane_ref,
                    exc_info=True,
                )
                return None, "task repository read failed"
            if row is None:
                return None, "task row absent"
            raw = getattr(row, "result", None)
            if not raw:
                return None, "task row carries no result"
            return self._task_result_content(raw), "task repository"
        try:
            from sqlmodel import Session, select

            from daemon.repositories.task.models import Task

            with Session(self.engine) as session:
                row = session.exec(
                    select(Task).where(Task.work_id == lane_ref)
                ).first()
        except Exception:  # noqa: BLE001 — UNKNOWN, never "fine"
            logger.warning(
                "[disk-watchdog] task read failed for %s", lane_ref,
                exc_info=True,
            )
            return None, "task read failed"
        if row is None:
            return None, "task row absent"
        raw = getattr(row, "result", None)
        if not raw:
            return None, "task row carries no result"
        return self._task_result_content(raw), "session"

    @staticmethod
    def _task_result_content(raw: object) -> str:
        """The agent's final text from a ``Task.result`` payload.

        The stored shape is ``{"success": true, "message_id": ...,
        "content": "<agent text>"}``; a non-JSON payload is treated as
        the text itself (the tolerant parser downstream copes with
        both).
        """
        text = raw if isinstance(raw, str) else str(raw or "")
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            return text
        if isinstance(parsed, dict):
            content = parsed.get("content")
            if isinstance(content, str):
                return content
        return text

    def _settle_lane_outcome(
        self,
        lane_ref: str,
        outcome: str,
        reclaimed_bytes: int,
        *,
        detail: str = "",
        base_s: int | None = None,
        cap_s: int | None = None,
    ) -> bool:
        """Record ONE lane's outcome into the anti-runaway lane state.

        IDEMPOTENT per ``lane_ref`` (the landed ``record_outcome`` is
        idempotent on ``last_lane_ref``): the state is written ONCE per
        lane and the settle alert is emitted ONCE per lane (never once
        per tick). ONLY lanes the watchdog dispatched settle — a
        front-door lane has no anchor row and never touches the spacing
        state.

        ``base_s`` / ``cap_s`` override the deadline the outcome arms
        (``0`` = the streak grows but NO deadline is armed — the failed
        lane's gate stays the post-void backoff).

        Returns True when the state was written (a FRESH settle).
        """
        try:
            population = self.fences.population()
            before = lane_state.read_state(self.engine, population)
            if lane_ref and before.last_lane_ref == lane_ref:
                return False
            lane_state.record_outcome(
                self.engine,
                population,
                lane_ref,
                outcome,
                reclaimed_bytes,
                noop_threshold_bytes=self.config.noop_threshold_bytes,
                base_s=(
                    int(self.config.backoff_base_s)
                    if base_s is None
                    else int(base_s)
                ),
                cap_s=(
                    int(self.config.backoff_cap_s)
                    if cap_s is None
                    else int(cap_s)
                ),
                min_spacing_s=self.config.min_spacing_s,
            )
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning(
                "[disk-watchdog] lane-state settle FAILED (lane=%s) — the "
                "anti-runaway deadline does not advance",
                lane_ref,
                exc_info=True,
            )
            return False
        # The settle ALERTS only when the lane's own reclaim result was
        # READ (productive / no-op). An UNKNOWN outcome (the task row is
        # absent or unreadable) and a FAILED one stay SILENT here: the
        # existing lane-outcome path already reports a failure, and a
        # completed lane with no readable result must not add a second
        # alert to a silent path.
        if outcome not in ("productive", "no-op"):
            return True
        measured_ratio, measured_avail, sampled_at = (
            self._current_reading()
        )
        self._hand_off(
            self._alert_once(
                key=("lane_settled", lane_ref, outcome),
                severity="caution",
                state="firing",
                text=(
                    f"disk watchdog reclaim lane {lane_ref} SETTLED as "
                    f"{outcome} (reclaimed {int(reclaimed_bytes)} B) — the "
                    "anti-runaway spacing state advanced (a no-op lane "
                    "doubles the backoff; a productive lane re-arms the "
                    "minimum spacing)."
                ),
                used_ratio=measured_ratio,
                avail_bytes=measured_avail,
                sampled_at=sampled_at,
                payload={
                    "lane_ref": lane_ref,
                    "outcome": outcome,
                    "reclaimed_bytes": int(reclaimed_bytes),
                    "detail": detail,
                },
                cfg=self.config,
                room_key=ROOM_KEY_SETTLED,
                room_state=f"{lane_ref}:{outcome}",
            )
        )
        return True

    def _settle_completed_lane(
        self, lane_ref: str, *, anchor_id: int | None = None, kind: str = ""
    ) -> None:
        """Settle a TERMINAL COMPLETED lane from its own Task.result.

        The reclaimed bytes live in the agent's FINAL TEXT (the PD-4a
        metrics block) — the tolerant parser reads them, the classifier
        decides productive vs no-op, and the lane state advances.

        An UNREADABLE result is recorded as ``"unknown"`` (fail-closed
        toward the backoff) — never as a productive lane.

        M2: when the result carries the lane's own PD-4a STEP-0
        self-check-stop block (0 B, before the census —
        ``stale_delivery`` / ``no_rm_batch``) the lane RAN NOTHING, so
        the settle becomes VOID-ON-SELF-CHECK-STOP
        (:meth:`_settle_self_check_stop`) instead of spending the 24 h
        rule-6 window on a lane that reclaimed zero bytes.

        ``anchor_id`` is the rule-6 anchor row the outcome check is
        settling (passed by ``_check_lane_outcome`` so the alert can
        name the voided anchor); ``None`` keeps the caller-compatible
        shape when no anchor was read.
        """
        content, detail = self._read_lane_task_result(lane_ref)
        if content is None:
            self._settle_lane_outcome(lane_ref, "unknown", 0, detail=detail)
            return
        try:
            stop = lane_state.classify_self_check_stop(content)
        except Exception:  # noqa: BLE001 — the detector never kills the tick
            logger.warning(
                "[disk-watchdog] self-check-stop classify FAILED for %s",
                lane_ref,
                exc_info=True,
            )
            stop = None
        if stop is not None:
            self._settle_self_check_stop(
                lane_ref, stop, detail=detail, anchor_id=anchor_id
            )
            return
        try:
            removed = lane_state.classify_removed_nothing(content)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[disk-watchdog] removed-nothing classify FAILED for %s",
                lane_ref,
                exc_info=True,
            )
            removed = None
        if removed is not None:
            self._settle_removed_nothing(
                lane_ref, removed, detail=detail, anchor_id=anchor_id
            )
            return
        try:
            reclaimed, actions = lane_state.parse_reclaimed_bytes(content)
            # FIX (settle-fix): caller-side, kind-aware settle. PD-4a
            # stays FIRST and unchanged; only when it finds NOTHING and
            # the lane is a stage-tree lane do we fall back to the
            # stage-tree receipt (bytes_freed = deleted bytes).
            if reclaimed is None and kind == "stage-tree":
                try:
                    receipt = stage_tree_leg.parse_stage_tree_receipt(content)
                    rf = getattr(receipt, "bytes_freed", None)
                    if rf is not None:
                        reclaimed = rf
                        actions = [
                            getattr(v, "path", "") for v in getattr(receipt, "retired", ()) or ()
                        ]
                except Exception:  # noqa: BLE001 — never raise out of the tick
                    logger.warning(
                        "[disk-watchdog] stage-tree receipt parse FAILED for %s",
                        lane_ref,
                        exc_info=True,
                    )
                    reclaimed = None
                    actions = []
            outcome = lane_state.classify_outcome(
                reclaimed,
                actions,
                noop_threshold_bytes=self.config.noop_threshold_bytes,
            )
        except Exception:  # noqa: BLE001 — never raise out of the tick
            logger.warning(
                "[disk-watchdog] lane result parse FAILED for %s",
                lane_ref,
                exc_info=True,
            )
            self._settle_lane_outcome(
                lane_ref, "unknown", 0, detail="result parse failed"
            )
            return
        self._settle_lane_outcome(
            lane_ref,
            outcome,
            int(reclaimed or 0),
            detail=detail,
        )

    def _settle_self_check_stop(
        self,
        lane_ref: str,
        stop: lane_state.SelfCheckStop,
        *,
        detail: str = "",
        anchor_id: int | None = None,
    ) -> None:
        """M2: settle a lane that HARD-STOPPED at its own STEP-0 self-check.

        The lane ran NOTHING (0 B, no census, no rm batch — the disk
        problem is untouched), so spending the 24 h rule-6 window on it
        is pure loss (the measured 2026-12-25 lane ``50b7ba35…``: the
        anchor stood and the window expired on a lane that reclaimed
        0 B). The settle, in order:

        (a) VOID the lane's rule-6 anchor —
            ``storage.void_anchor_by_lane_ref`` (hard DELETE by the
            lane's reference; idempotent: a repeat finds no row and
            deletes nothing);
        (c) record the NEW outcome token ``"self-check-stop"`` with
            0 B — the streak grows and the exponential deadline arms
            (base ``backoff_base_s`` 3600 s, cap ``backoff_cap_s``
            21600 s → 1 h, 2 h, 4 h, 6 h, 6 h …);
        (b) write the K2 post-void backoff row naming the SAME instant
            the lane state armed (read back from the state, so the
            spacing gate and the backoff gate are byte-identical — the
            dual backoff);
        (d) emit ONE caution alert naming the lane, the kind token, the
            missing markers, the loaded version/sha, the voided anchor
            id and the deadline (room ``settled``).

        IDEMPOTENCE: the state settle is idempotent per ``lane_ref`` and
        the alert is gated on a FRESH settle, so a second observe of the
        same lane re-voids nothing (no row left) and re-alerts nothing.
        """
        population = self.fences.population()
        # (a) THE VOID — release the window this no-op lane holds.
        voided = 0
        try:
            voided = storage.void_anchor_by_lane_ref(self.engine, lane_ref)
        except Exception:  # noqa: BLE001 — the settle + alert still run
            logger.warning(
                "[disk-watchdog] self-check-stop anchor VOID failed "
                "(lane=%s) — the anchor row may survive; inspect "
                "disk_watchdog_lane_anchor",
                lane_ref,
                exc_info=True,
            )
        # (c) THE SETTLE — the new outcome token arms the deadline.
        fresh = self._settle_lane_outcome(
            lane_ref,
            "self-check-stop",
            0,
            detail=detail or f"self-check-stop ({stop.kind})",
        )
        # (b) THE K2 ROW — the SAME instant the lane state armed (read
        # back from the state: the dual backoff names ONE deadline).
        deadline = ""
        try:
            state = lane_state.read_state(self.engine, population)
            deadline = str(getattr(state, "next_auto_dispatch_at", "") or "")
            if deadline:
                storage.set_backoff(self.engine, population, deadline)
        except Exception:  # noqa: BLE001 — the alert still fires
            logger.warning(
                "[disk-watchdog] self-check-stop backoff write FAILED "
                "(lane=%s) — the K2 gate may stay open this tick",
                lane_ref,
                exc_info=True,
            )
        if not fresh:
            # A repeat observe (the void failed on the first pass and
            # the anchor stood, or a racing tick): never re-alert.
            return
        # (d) THE ALERT — once per lane.
        markers = ", ".join(stop.missing_markers) if stop.missing_markers else ""
        identity = " ".join(
            part
            for part in (
                f"loaded version={stop.loaded_version}"
                if stop.loaded_version
                else "",
                f"sha256={stop.loaded_sha256}" if stop.loaded_sha256 else "",
            )
            if part
        )
        measured_ratio, measured_avail, sampled_at = (
            self._current_reading()
        )
        self._hand_off(
            self._alert_once(
                key=("lane_self_check_stop", lane_ref),
                severity="caution",
                state="firing",
                text=(
                    f"disk watchdog reclaim lane {lane_ref} "
                    f"SELF-CHECK-STOP ({stop.kind}): the lane hard-stopped "
                    "at its own STEP-0 self-check BEFORE the census and "
                    "reclaimed 0 B — the rule-6 anchor "
                    f"(id={anchor_id if anchor_id is not None else 'unknown'}) "
                    f"was VOIDED ({voided} row(s)) and the next automatic "
                    f"dispatch is refused until {deadline or 'unknown'} "
                    "(the post-void backoff names the same instant)."
                    + (f" Missing markers: {markers}." if markers else "")
                    + (f" {identity}." if identity else "")
                ),
                used_ratio=measured_ratio,
                avail_bytes=measured_avail,
                sampled_at=sampled_at,
                payload={
                    "lane_ref": lane_ref,
                    "outcome": "self-check-stop",
                    "kind": stop.kind,
                    "missing_markers": list(stop.missing_markers),
                    "loaded_version": stop.loaded_version,
                    "loaded_sha256": stop.loaded_sha256,
                    "voided_anchor_id": anchor_id,
                    "anchors_voided": voided,
                    "backoff_until": deadline,
                    "detail": detail,
                },
                cfg=self.config,
                room_key=ROOM_KEY_SETTLED,
                room_state=f"{lane_ref}:self-check-stop",
            )
        )

    def _settle_removed_nothing(
        self,
        lane_ref: str,
        removed: Any,
        *,
        detail: str = "",
        anchor_id: int | None = None,
    ) -> None:
        """FIX-1b: settle a lane that RAN but removed NOTHING.

        The leg ran and the close gate removed no tree (all KEEP/REFUSE),
        so the 24 h rule-6 window must not be spent on it: the anchor is
        VOIDED, the outcome token ``removed-nothing`` is recorded (0 B),
        the streak grows + the exponential deadline arms, and the K2
        backoff row names the SAME instant. An alert fires ONCE.

        Distinct from ``self-check-stop`` (the STEP-0 stale-body stop)
        and from ``no-op`` (the leader-ratified keep-anchor case).
        """
        population = self.fences.population()
        voided = 0
        try:
            voided = storage.void_anchor_by_lane_ref(self.engine, lane_ref)
        except Exception:  # noqa: BLE001
            logger.warning(
                "[disk-watchdog] removed-nothing anchor VOID failed "
                "(lane=%s) — the anchor row may survive",
                lane_ref,
                exc_info=True,
            )
        fresh = self._settle_lane_outcome(
            lane_ref,
            "removed-nothing",
            0,
            detail=detail or "removed-nothing (no tree retired)",
        )
        deadline = ""
        try:
            state = lane_state.read_state(self.engine, population)
            deadline = str(getattr(state, "next_auto_dispatch_at", "") or "")
            if deadline:
                storage.set_backoff(self.engine, population, deadline)
        except Exception:  # noqa: BLE001
            logger.warning(
                "[disk-watchdog] removed-nothing backoff write FAILED "
                "(lane=%s)",
                lane_ref,
                exc_info=True,
            )
        if not fresh:
            return
        measured_ratio, measured_avail, sampled_at = (
            self._current_reading()
        )
        self._hand_off(
            self._alert_once(
                key=("lane_removed_nothing", lane_ref),
                severity="caution",
                state="firing",
                text=(
                    f"disk watchdog reclaim lane {lane_ref} "
                    "REMOVED-NOTHING: the stage-tree close gate retired no "
                    "tree (all KEEP/REFUSE) — the rule-6 anchor "
                    f"(id={anchor_id if anchor_id is not None else 'unknown'}) "
                    f"was VOIDED ({voided} row(s)) and the next automatic "
                    f"dispatch is refused until {deadline or 'unknown'} "
                    "(the post-void backoff names the same instant)."
                ),
                used_ratio=measured_ratio,
                avail_bytes=measured_avail,
                sampled_at=sampled_at,
                payload={
                    "lane_ref": lane_ref,
                    "outcome": "removed-nothing",
                    "voided_anchor_id": anchor_id,
                    "anchors_voided": voided,
                    "backoff_until": deadline,
                    "detail": detail,
                },
                cfg=self.config,
                room_key=ROOM_KEY_SETTLED,
                room_state=f"{lane_ref}:removed-nothing",
            )
        )

    def _dispatch_ledger_anchor_fallback(self) -> Any | None:
        """The settle's SECOND anchor source: the dispatch ledger.

        THE NULL WRITER, closed on the credence side. The settle is
        anchor-gated: ``_check_lane_outcome`` reads
        ``storage.latest_anchor`` (the watchdog's OWN anchor table) and
        takes the anchor's ``lane_ref`` — a row only the watchdog's
        internal dispatch writes (the actuation rule-6 reservation). A
        lane dispatched ANY other way (front door, another Ari, a system
        wake) freed real gigabytes that the ledger booked as nothing.

        This fallback reads the DISPATCH LEDGER instead —
        ``storage.latest_dispatch_ledger_anchor`` over ``_SETTLE_LEDGER_KINDS``
        (exactly the actuation vocabulary), the same TERMINAL + in-window
        + final-line ``kind=`` contract the rule-6 fence already trusts —
        and returns a LIGHTWEIGHT anchor VIEW (never a row write):
        ``id=None`` (there is no anchor row to void — the failed-lane
        branch skips the void), ``kind`` from the row's own token,
        ``lane_ref`` = the job id, ``dispatched_at`` = the row's
        ``created_at`` (leader ruling 3: the DISPATCH moment, never a
        terminal time — the same stamp the fence's ledger read uses).

        Failure posture: a ledger read failure is LOGGED and the settle
        is SKIPPED this tick (fail-closed toward "no credence yet" — the
        next tick retries; it is never read as a settled pass). Returns
        None when no in-window ledger lane matches.
        """
        population = self.fences.population()
        try:
            row = storage.latest_dispatch_ledger_anchor(
                self.engine,
                population,
                kinds=_SETTLE_LEDGER_KINDS,
                window_s=LANE_WINDOW_S,
            )
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning(
                "[disk-watchdog] settle dispatch-ledger anchor read "
                "failed — no credence this tick (retried next tick)",
                exc_info=True,
            )
            return None
        if row is None:
            return None
        kind = (
            extract_kind_token(str(getattr(row, "message", "") or ""))
            or ""
        )
        return SimpleNamespace(
            id=None,
            kind=kind,
            lane_ref=str(getattr(row, "job_id", "") or ""),
            dispatched_at=str(getattr(row, "created_at", "") or ""),
            population=population,
            anchor_source="dispatch-ledger",
        )

    def _check_lane_outcome(self) -> None:
        """I2: a DEAD lane must never stay silent behind a 24 h anchor.

        Reads the LATEST anchor (rule 6) and, when it carries a
        ``lane_ref``, the JobItem through the daemon's OWN repositories
        (K4(a) term 1: in-process, no DSN). TERMINAL FAILED/DEAD ⇒ VOID
        the anchor (a retry becomes admissible) + a loud alert carrying
        the job's error; QUEUED/ACTIVE/DONE ⇒ the anchor stands —
        EXCEPT the M2 self-check-stop: a DONE lane whose own result
        block says it hard-stopped at STEP-0 (0 B, before the census)
        RELEASES the anchor via ``_settle_completed_lane``; an
        UNREADABLE row ⇒ UNKNOWN ⇒ alert (never assume success).

        When the watchdog's own anchor table has NO row, the settle
        falls back to the DISPATCH LEDGER
        (:meth:`_dispatch_ledger_anchor_fallback`): a lane dispatched by
        another writer (front door, another Ari, a system wake) writes
        no anchor row, but its terminal job row — commission final line
        ``kind=<token>`` — is discoverable, and the settle credits it
        exactly like an anchored lane. The fence's own rule-6 gate
        (``Fences.check_lane_window``) keeps its independent two-source
        read; this fallback is the CREDENCE side only and never writes
        an anchor row.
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
            anchor = self._dispatch_ledger_anchor_fallback()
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
            # R2: an UNKNOWN lane counts as a no-op (fail-closed toward
            # the anti-runaway backoff) — recorded ONCE per lane.
            self._settle_lane_outcome(
                lane_ref, "unknown", 0, detail="job repository unavailable"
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
            self._settle_lane_outcome(
                lane_ref,
                "unknown",
                0,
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
            # R2 (disk-cleanup-v2): a TERMINAL COMPLETED lane SETTLES —
            # the reclaimed bytes come from the lane's own Task.result
            # (the PD-4a block), and the anti-runaway lane state
            # advances (productive → min spacing; no-op → doubled
            # backoff). The settle is idempotent per lane_ref.
            if state == "done":
                # R2 (disk-cleanup-v2) + M2: the settle reads the lane's
                # own result — a productive lane spends the window, a
                # plain no-op lane spends it, a SELF-CHECK-STOP lane
                # RELEASES it (the anchor id rides along so the alert
                # names what was voided).
                self._settle_completed_lane(
                    lane_ref,
                    anchor_id=getattr(anchor, "id", None),
                    kind=str(getattr(anchor, "kind", "") or ""),
                )
                return
            # L3: a lane stuck queued/active beyond the bound will NEVER
            # terminalize on its own — a PRE-EXISTING silence. Say it once.
            if state in ("queued", "active") and age_s > LANE_STALL_S:
                measured_ratio, measured_avail, sampled_at = (
                    self._current_reading()
                )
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
                        used_ratio=measured_ratio,
                        avail_bytes=measured_avail,
                        sampled_at=sampled_at,
                        payload={
                            "lane_ref": lane_ref,
                            "state": state,
                            "anchor_age_s": age_s,
                            "stall_s": LANE_STALL_S,
                        },
                        cfg=self.config,
                        room_key=ROOM_KEY_HEALTH,
                    )
                )
            return
        error = self._lane_error_text(job, lane_ref)
        anchor_id = getattr(anchor, "id", None)
        logger.error(
            "[disk-watchdog] reclaim lane %s TERMINAL %s (%s): %s — "
            "VOIDING the rule-6 anchor + refusing retries for %ss "
            "(post-void backoff)",
            lane_ref, state or "?", why or "?", error, POST_VOID_BACKOFF_S,
        )
        if anchor_id is not None:
            try:
                self.fences.void_anchor(int(anchor_id))
            except Exception:  # noqa: BLE001 — the alert still fires
                logger.exception(
                    "[disk-watchdog] lane-outcome anchor VOID failed "
                    "(anchor id=%s)", anchor_id,
                )
        # else: a dispatch-ledger anchor (no row) — nothing to void; the
        # backoff below is still the failed lane's retry gate.
        anchor_note = (
            f"the rule-6 anchor (id={anchor_id}) was VOIDED"
            if anchor_id is not None
            else "no anchor row existed (dispatch-ledger anchor — nothing "
            "to void)"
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
        measured_ratio, measured_avail, sampled_at = (
            self._current_reading()
        )
        self._hand_off(
            self._alert_once(
                key=("lane_start_failed", lane_ref),
                severity="critical",
                state="firing",
                text=(
                    f"disk watchdog reclaim lane {lane_ref} TERMINAL "
                    f"(state={state}, reason={why or '?'}, error={error}) "
                    "— the reclaim did NOT run; "
                    f"{anchor_note} and a retry is refused for "
                    f"{POST_VOID_BACKOFF_S}s (post-void backoff) so the "
                    "disk problem is worked once, not every tick."
                ),
                used_ratio=measured_ratio,
                avail_bytes=measured_avail,
                sampled_at=sampled_at,
                payload={
                    "lane_ref": lane_ref,
                    "state": state,
                    "terminal_reason": why,
                    "error": error,
                    "anchor_id": anchor_id,
                    "anchor_source": getattr(
                        anchor, "anchor_source", "anchor-row"
                    ),
                    "backoff_s": POST_VOID_BACKOFF_S,
                },
                cfg=self.config,
                room_key=ROOM_KEY_HEALTH,
            )
        )
        # R2: a FAILED lane counts as a no-op in the anti-runaway lane
        # state (the reclaim did not run) — the streak grows so the NEXT
        # no-op lane doubles the backoff. The failed lane does NOT arm a
        # SECOND deadline: the 15-minute POST-VOID backoff (the existing
        # mechanism, written just above) stays the failed lane's
        # effective gate — a lane that failed once must be retried after
        # that window, not after an hour (the K2 contract: "after the
        # window exactly ONE dispatch runs").
        self._settle_lane_outcome(
            lane_ref,
            "failed",
            0,
            detail=f"terminal {state or '?'} ({why or '?'})",
            base_s=0,
            cap_s=0,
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
        used_ratio: float | None = None,
        avail_bytes: int | None = None,
        sampled_at: str | None = None,
    ) -> None:
        """NEW-1: the SAME receipt key as ``follow_through``'s DISPATCHED
        alert — a lane is announced EXACTLY ONCE whichever path fires,
        with the REAL telemetry. The ROOM state is the lane ref (v2.1):
        the same lane's receipt reaches the room once, whichever path.

        NO MEASUREMENT BY DEFAULT: the receipt carries NO disk reading
        unless the caller hands one in (``None`` renders the explicit
        no-measurement line — never a fake ``0.0000``/``0B`` pair).

        ``sampled_at`` is the ABSOLUTE stamp of the reading the receipt
        carries (the caller's own stamp): it is what makes the rendered
        age honest.  It rides the receipt only when the receipt carries
        a reading — a receipt with no measurement carries no stamp."""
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
            sampled_at=sampled_at,
            payload=payload,
            cfg=self.config,
            room_key=ROOM_KEY_DISPATCH,
            room_state=str(payload.get("lane_ref", "") or ""),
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
                used_ratio=None,
                avail_bytes=None,
                payload={"error": f"{type(exc).__name__}: {exc}"},
                cfg=self.config,
                room_key=ROOM_KEY_HEALTH,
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
        self, verdict: ReclaimVerdict, *, reason: str, mode: str = "auto"
    ) -> None:
        """Hand the async follow-through to the daemon loop (or run it
        on our own thread in a fresh loop).

        ``mode`` (disk-cleanup-v2 §2) selects the fence set the
        follow-through reads: ``auto`` (the cap-level tick),
        ``auto-critical`` (the metric event), ``timer`` (the hourly
        row's request) or ``manual`` (the operator request).
        """
        self._hand_off(self.follow_through(verdict, reason=reason, mode=mode))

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
            used_ratio=None,
            avail_bytes=None,
            payload={"gap_s": gap_s, "threshold_s": threshold_s},
            cfg=self.config,
            room_key=ROOM_KEY_HEALTH,
        )

    def _maybe_emit_critical_alert(self) -> None:
        """Hand the CRITICAL human alert to the loop (design §7).

        The alert fires on every tick whose verdict is CRITICAL; the
        module owns the durable 6 h limit, so the call is cheap and
        idempotent. The import is LAZY (the module may not be landed
        yet — an ImportError is logged at debug and the tick continues)
        and the hand-off NEVER raises out of the tick.
        """
        verdict = self.evaluator.last_verdict
        if verdict is None or not getattr(verdict, "critical", False):
            return
        try:
            self._hand_off(self._emit_critical_human_alert(verdict))
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning(
                "[disk-watchdog] critical-alert hand-off FAILED", exc_info=True
            )

    async def _emit_critical_human_alert(self, verdict: ReclaimVerdict) -> None:
        """Emit the critical human alert and record the receipt.

        The SERVICE records the alert row from the returned dict (the
        module never writes it) — so the daemon-side ledger carries the
        channel, the reason and the 6 h window.
        """
        try:
            from .human_alert import emit_critical_alert

            result = await emit_critical_alert(self, verdict, None)
        except ImportError:
            logger.debug(
                "[disk-watchdog] human_alert module not available yet — "
                "the critical alert is skipped"
            )
            return
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning(
                "[disk-watchdog] critical human alert FAILED", exc_info=True
            )
            return
        if not isinstance(result, dict):
            result = {"sent": False, "reason": "no result"}
        notified_at = str(result.get("notified_at") or "")
        await self._alert_once(
            key=("critical_human_alert", notified_at or "skipped"),
            severity="critical",
            state="firing",
            text=(
                "disk watchdog CRITICAL breach — the human alert path ran "
                f"(channel={result.get('channel', 'none')}, "
                f"sent={bool(result.get('sent'))}, "
                f"reason={result.get('reason', '')})"
            ),
            used_ratio=verdict.used_ratio,
            avail_bytes=verdict.avail_bytes,
            sampled_at=verdict.sampled_at,
            payload={"human_alert": result},
            cfg=self.config,
            # v2.1: the room hears the NOTICE, not every tick's receipt —
            # the state is the notice stamp ("skipped" while the durable
            # 6 h limit holds the path).
            room_key=ROOM_KEY_CRITICAL_NOTICE,
            room_state=notified_at or "skipped",
        )

    def _maybe_run_owner_tap(self) -> None:
        """Hand the OWNER TAP to the loop (design §9).

        The tap runs on every verdict at or above the cap (it notifies
        the owner of a big leftover — it NEVER deletes anything). The
        module owns the 600 s scan interval and the 6 h per-owner limit.
        """
        verdict = self.evaluator.last_verdict
        if verdict is None:
            return
        if not (
            verdict.sustained or getattr(verdict, "critical", False)
        ):
            return
        if not self.config.owner_notice_enabled:
            return
        try:
            self._hand_off(self._emit_owner_tap(verdict))
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning(
                "[disk-watchdog] owner-tap hand-off FAILED", exc_info=True
            )

    def _maybe_run_deleted_open(self) -> None:
        """Hand the DELETED-BUT-OPEN estimate to the loop (R10).

        Runs on every verdict at or above the cap (sustained or
        critical) regardless of the owner-notice knob: the estimate
        has its own 600 s per-population gate. Read-only /proc scan +
        notify only. The tick never dies here.
        """
        verdict = self.evaluator.last_verdict
        if verdict is None:
            return
        if not (
            verdict.sustained or getattr(verdict, "critical", False)
        ):
            return
        try:
            self._hand_off(self._emit_deleted_open(verdict))
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning(
                "[disk-watchdog] deleted-open hand-off FAILED", exc_info=True
            )

    async def _emit_deleted_open(self, verdict: ReclaimVerdict) -> None:
        """Run the deleted-open pass and record its receipt."""
        try:
            from .deleted_open import run_deleted_open

            result = await run_deleted_open(self, verdict)
        except ImportError:
            logger.debug(
                "[disk-watchdog] deleted_open module not available yet — "
                "the deleted-open estimate is skipped"
            )
            return
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning(
                "[disk-watchdog] deleted-open pass FAILED", exc_info=True
            )
            return
        if not isinstance(result, dict):
            result = {"scanned": False, "skipped_reason": "no result"}
        scan = result.get("scan")
        if isinstance(scan, dict):
            self._last_deleted_open = scan
        if result.get("skipped_reason") == "scan-interval":
            # A rate-limit skip writes NO alert row (nothing new).
            return
        if isinstance(scan, dict) and scan.get("top_holders"):
            # R10 item 5: the holders reach the human-facing board card
            # (the SAME deduped disk-owner-tap card, refreshed in place).
            try:
                from .owner_tap import post_deleted_open_board

                post_deleted_open_board(self, scan, verdict)
            except Exception:  # noqa: BLE001 — the card is best-effort
                logger.warning(
                    "[disk-watchdog] deleted-open board card FAILED",
                    exc_info=True,
                )
        lines = [str(line) for line in result.get("lines") or []]
        if not lines:
            # disk-watchdog v2.1 (requirement B, service side): a MEASURED
            # ZERO renders no line — there is nothing to say. No row, no
            # room line (the old "estimate skipped" fallback text turned a
            # zero into an alert every scan).
            return
        text = "; ".join(lines)
        scan_minute = storage.now_iso()[:16]
        room_key, room_state, room_mute = self._deleted_open_room_state(scan)
        await self._alert_once(
            key=("deleted_open", scan_minute),
            severity=(
                "critical"
                if getattr(verdict, "critical", False)
                else "caution"
            ),
            state="firing",
            text=text,
            used_ratio=verdict.used_ratio,
            avail_bytes=verdict.avail_bytes,
            sampled_at=verdict.sampled_at,
            payload={"deleted_open": result},
            cfg=self.config,
            room_key=room_key,
            room_state=room_state,
            room_mute=room_mute,
        )

    def _deleted_open_room_state(
        self, scan: dict | None
    ) -> tuple[str | None, str | None, bool]:
        """The deleted-open emission's ROOM state (v2.1 requirement B).

        * the estimate is AT OR BELOW the alert threshold
          (``limits.disk_watchdog_deleted_open_alert_bytes``) — the room
          is MUTED for this emission (the row still records it);
        * ABOVE the threshold — key ``deleted_open``, state
          ``"above:" + sha1(sorted (pid, bytes) holder pairs)[:16]``: the
          same holders with the same sizes suppress, a changed holder set
          posts;
        * UNAVAILABLE (no byte estimate) — not muted: the error line is
          said once and then suppressed by its own text token (a changed
          error text posts again).

        Returns ``(room_key, room_state, room_mute)``.
        """
        data = scan if isinstance(scan, dict) else {}
        total = data.get("deleted_open_bytes")
        if total is None:
            return ROOM_KEY_DELETED_OPEN, None, False
        try:
            threshold = int(
                getattr(self.config, "deleted_open_alert_bytes", 0) or 0
            )
        except (TypeError, ValueError):
            threshold = 0
        if int(total) <= threshold:
            return None, None, True
        pairs: list[tuple[int, int]] = []
        for holder in data.get("top_holders") or []:
            if not isinstance(holder, dict):
                continue
            try:
                pairs.append(
                    (int(holder.get("pid", 0) or 0), int(holder.get("bytes", 0) or 0))
                )
            except (TypeError, ValueError):
                continue
        pairs.sort()
        digest = hashlib.sha1(
            ";".join(f"{pid}:{size}" for pid, size in pairs).encode("utf-8")
        ).hexdigest()[:16]
        return ROOM_KEY_DELETED_OPEN, f"above:{digest}", False

    async def _emit_owner_tap(self, verdict: ReclaimVerdict) -> None:
        """Run the owner tap and record its receipt (once per scan)."""
        try:
            from .owner_tap import run_owner_tap

            result = await run_owner_tap(self, verdict)
        except ImportError:
            logger.debug(
                "[disk-watchdog] owner_tap module not available yet — the "
                "owner tap is skipped"
            )
            return
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning("[disk-watchdog] owner tap FAILED", exc_info=True)
            return
        if not isinstance(result, dict):
            result = {"enabled": False, "skipped_reason": "no result"}
        # The alert is about a SCAN: a tap that skipped its own interval
        # has nothing new to report.
        if not result.get("entries") and result.get("skipped_reason"):
            return
        scan_minute = str(
            result.get("scan_at") or result.get("scanned_at") or ""
        )[:16]
        if not scan_minute:
            scan_minute = storage.now_iso()[:16]
        entries = result.get("entries") or []
        notices_sent = result.get("notices_sent") or []
        unattributed = result.get("unattributed") or []
        await self._alert_once(
            key=("owner_tap", scan_minute),
            severity="caution",
            state="firing",
            text=(
                "disk watchdog owner tap ran — leftover /tmp entries were "
                f"attributed to their owners "
                f"(entries={len(entries)}, "
                f"notices_sent={len(notices_sent)}, "
                f"unattributed={len(unattributed)}) — nothing "
                "was deleted."
            ),
            used_ratio=verdict.used_ratio,
            avail_bytes=verdict.avail_bytes,
            sampled_at=verdict.sampled_at,
            payload={"owner_tap": result},
            cfg=self.config,
            # v2.1: the ROOM state is the FINDINGS — a sent notice or a new
            # entry is a change; identical findings scan after scan are not.
            room_key=ROOM_KEY_OWNER_TAP,
            room_state=_owner_tap_room_state(entries, notices_sent, unattributed),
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
        # disk-cleanup-v2 §7/§9: the CRITICAL human alert and the OWNER
        # TAP are tick-health side paths — neither dispatches a lane and
        # neither may kill the tick.
        self._maybe_emit_critical_alert()
        self._maybe_run_owner_tap()
        self._maybe_run_deleted_open()
        # M4 fail-loud: observe the backstop row's health EVERY tick and
        # notice on RED / on recovery. Never opens the row; observes only.
        try:
            self._tick_backstop_health()
        except Exception:  # noqa: BLE001 — never kill the tick
            logger.warning(
                "[disk-watchdog] backstop health tick failed", exc_info=True
            )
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
                used_ratio=None,
                avail_bytes=None,
                payload={
                    "mount": self.config.mount,
                    "last_error": getattr(self.sampler, "last_error", ""),
                    "age_s": age,
                },
                cfg=self.config,
                room_key=ROOM_KEY_HEALTH,
            )
        )

    def _tick_backstop_health(self) -> None:
        """M4 fail-loud: observe the backstop row's health on every tick.

        Emits ONE critical notice when RED (deduped per key) and ONE
        ``resolved`` notice on a red->green transition.  Observes only —
        never opens the row, never bypasses ``on_no_data=closed``.
        """
        try:
            from . import schedule_health as _sh

            if getattr(self, "_ensure_backstop", True):
                health = _sh.evaluate_backstop_health(service=self)
            else:
                health = _sh.evaluate_backstop_health()
        except Exception as exc:  # noqa: BLE001 — fail-closed
            from .schedule_health import BackstopHealth

            health = BackstopHealth(
                state="red",
                reason=f"definition_unreadable",
                metric="",
                detail=str(exc),
            )

        prev = self._backstop_health_state
        self._backstop_health_state = health.state

        if health.state == "red":
            measured_ratio, measured_avail, sampled_at = (
                self._current_reading()
            )
            self._hand_off(
                self._alert_once(
                    key=("backstop_health", "red"),
                    severity="critical",
                    state="firing",
                    text=(
                        "disk watchdog backstop health RED: metric="
                        f"{health.metric!r} reason={health.reason!r} "
                        f"system_key={BACKSTOP_SYSTEM_KEY!r}"
                    ),
                    used_ratio=measured_ratio,
                    avail_bytes=measured_avail,
                    sampled_at=sampled_at,
                    payload={
                        "metric": health.metric,
                        "reason": health.reason,
                        "system_key": BACKSTOP_SYSTEM_KEY,
                        "health": "red",
                    },
                    cfg=self.config,
                    room_key=ROOM_KEY_HEALTH,
                )
            )
        elif prev == "red":
            measured_ratio, measured_avail, sampled_at = (
                self._current_reading()
            )
            self._hand_off(
                self._alert_once(
                    key=("backstop_health", "green"),
                    severity="critical",
                    state="resolved",
                    text=(
                        "disk watchdog backstop health RESOLVED: metric="
                        f"{health.metric!r} system_key={BACKSTOP_SYSTEM_KEY!r}"
                    ),
                    used_ratio=measured_ratio,
                    avail_bytes=measured_avail,
                    sampled_at=sampled_at,
                    payload={
                        "metric": health.metric,
                        "reason": "resolved",
                        "system_key": BACKSTOP_SYSTEM_KEY,
                        "health": "green",
                    },
                    cfg=self.config,
                    room_key=ROOM_KEY_HEALTH,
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
        self, verdict: ReclaimVerdict, *, reason: str = "", mode: str = "auto"
    ) -> dict:
        """The async half of a sustained verdict: fences → dispatch →
        alerts (rule 5: report, never silence).

        ``mode`` (disk-cleanup-v2 §2) selects the fence set — it is
        handed to BOTH the fence read and the actuator, so the receipt
        says which gates applied.
        """
        outcome: dict = {
            "sustained": bool(verdict.sustained),
            "reason": reason,
            "mode": mode,
            "level": str(getattr(verdict, "level", "none") or "none"),
            "authorised_by": str(
                getattr(verdict, "authorised_by", "evaluator") or "evaluator"
            ),
        }
        severity = "critical" if verdict.relay else "caution"
        trigger_text = self._trigger_text(verdict, mode)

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
                sampled_at=verdict.sampled_at,
                payload={"reason": verdict.reason},
                cfg=self.config,
                room_key=ROOM_KEY_HEALTH,
            )
            outcome["dispatched"] = False
            outcome["refused"] = "config degraded (fail-closed)"
            return outcome

        # The fences (rule 6 + rule 3 + the M2 consecutive-void cap) —
        # the pre-dispatch read.
        decision = self.fences.pre_dispatch(verdict.kind, mode=mode)
        if not decision.admissible:
            refused_text = (
                f"disk watchdog {trigger_text} — reclaim lane REFUSED by "
                "fences: " + decision.reason_text
            )
            await self._alert_once(
                key=("fence_refusal", decision.reason_text[:120]),
                severity=severity,
                state="firing",
                text=refused_text,
                used_ratio=verdict.used_ratio,
                avail_bytes=verdict.avail_bytes,
                sampled_at=verdict.sampled_at,
                payload={
                    "census": decision.census,
                    "reasons": list(decision.reasons),
                    "mode": mode,
                },
                cfg=self.config,
                # v2.1: the REASON is the room state — the same reason
                # suppresses, a changed reason posts.
                room_key=ROOM_KEY_REFUSAL,
                room_state=decision.reason_text,
            )
            if getattr(decision, "void_streak_cap_engaged", False):
                # M2: the consecutive-void cap FIRST engaged — ONE
                # critical notice per key (never silent, never per-tick
                # spam; the per-key dedupe governs the repeat).
                population = self.fences.population()
                cap = int(getattr(self.config, "void_streak_cap", 3))
                await self._alert_once(
                    key=("void_streak_cap", population),
                    severity="critical",
                    state="firing",
                    text=(
                        "disk watchdog consecutive-void cap ENGAGED for "
                        f"{population}: {cap} consecutive self-check-stop "
                        "lanes — dispatch STOPPED (operator attention "
                        "required; a productive lane lifts the cap)."
                    ),
                    used_ratio=verdict.used_ratio,
                    avail_bytes=verdict.avail_bytes,
                    sampled_at=verdict.sampled_at,
                    payload={
                        "cap": cap,
                        "population": population,
                        "reasons": list(decision.reasons),
                        "mode": mode,
                    },
                    cfg=self.config,
                    room_key=ROOM_KEY_CRITICAL_NOTICE,
                    room_state="void_streak_cap",
                )
            outcome["dispatched"] = False
            outcome["refused"] = decision.reason_text
            return outcome

        # The authorised dispatch (verdict-gated; the evaluator's token
        # is burned inside). C1: the dispatcher is a COROUTINE — it must
        # be awaited, or the enqueue never happens and the receipt names
        # a phantom lane.
        result = await self.actuator.dispatch_reclaim_lane(
            verdict, reason=reason, mode=mode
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
                    f"disk watchdog {trigger_text} — reclaim lane "
                    f"DISPATCHED: kind={verdict.kind} "
                    f"agent={result.agent_id} lane_ref={result.lane_ref}"
                ),
                used_ratio=verdict.used_ratio,
                avail_bytes=verdict.avail_bytes,
                sampled_at=verdict.sampled_at,
                payload={
                    "lane_ref": result.lane_ref,
                    "agent": result.agent_id,
                    "kind": verdict.kind,
                    "mode": mode,
                    "level": outcome["level"],
                    "authorised_by": outcome["authorised_by"],
                },
                cfg=self.config,
                room_key=ROOM_KEY_DISPATCH,
                room_state=result.lane_ref,
            )
            outcome["lane_ref"] = result.lane_ref
            outcome["agent"] = result.agent_id
        else:
            await self._alert_once(
                key=("dispatch_refused", result.refused_reason[:120]),
                severity=severity,
                state="firing",
                text=(
                    f"disk watchdog {trigger_text} — dispatch REFUSED: "
                    + result.refused_reason
                ),
                used_ratio=verdict.used_ratio,
                avail_bytes=verdict.avail_bytes,
                sampled_at=verdict.sampled_at,
                payload={
                    "reason": result.refused_reason,
                    "mode": mode,
                    "authorised_by": outcome["authorised_by"],
                },
                cfg=self.config,
                room_key=ROOM_KEY_DISPATCH_REFUSED,
                room_state=result.refused_reason,
            )
            outcome["refused"] = result.refused_reason
        return outcome

    def _trigger_text(self, verdict: ReclaimVerdict, mode: str) -> str:
        """The receipt's trigger phrase — HONEST about what opened it.

        An operator override is NOT a sustained breach and never reads
        as one; the critical leg reads as the critical breach it is.
        The WORK-DUE authorisation (M3b) is neither: it is a MEASURED
        fact (aged stage trees >= 1) and it reads as exactly that.
        """
        authorised_by = str(getattr(verdict, "authorised_by", "") or "")
        if authorised_by == "operator-override":
            return f"operator override ({mode})"
        if authorised_by == "work-due" or getattr(verdict, "work_due", False):
            return f"work due ({mode})"
        if getattr(verdict, "critical", False):
            return f"critical breach ({mode})"
        return f"sustained breach ({mode})"

    # ── the manual path (the tools' contract) ───────────────────────────

    async def run_now(
        self,
        *,
        reason: str,
        requester_instance_id: str = "",
        requester_agent_id: str = "",
        trigger: str = "manual",
    ) -> dict:
        """A request cycle: ONE fresh tick + the SAME fences.

        ``trigger`` (disk-cleanup-v2 §§2/§8) is the DECLARED request kind
        — ``"manual"`` (an operator request) or ``"timer"`` (the hourly
        row's request). It selects the EFFECTIVE MODE, which selects the
        fence set:

        * ``manual`` bypasses rule 6 + the spacing/backoff gates; the
          one-lane census (rule 3) still binds;
        * ``timer`` obeys EVERY gate (rule 6 + spacing + backoff +
          census).

        A SCHEDULER-SPAWNED requester is forced to ``timer`` even when
        it declares ``manual`` (leader ruling 5): the hourly row must
        never mint a manual bypass. The detection is SERVICE-SIDE (the
        service owns the instance repository) — an unreadable instance
        row or an absent dispatch intent leaves the DECLARED trigger
        honoured (and the timer path stays honest either way).

        The evaluator remains the ONLY authoriser: a request that does
        not carry a sustained/critical verdict is authorised by an
        OPERATOR OVERRIDE — a verdict the EVALUATOR mints
        (``mint_operator_override``), never one a caller builds.

        M3b (URGENT#6): the TIMER path at a non-breaching level NEVER
        mints that operator override — the override is the MANUAL
        bypass. The timer path asks whether WORK is due and the
        evaluator answers from a MEASURED fact (``mint_work_due``: aged
        stage trees >= 1): aged >= 1 -> the work-due mint (kind=
        stage-tree) -> the SAME fences in the TIMER mode; aged == 0 ->
        the typed refusal, with NOTHING dispatched (no mint, no anchor,
        no token). The MANUAL path is unchanged.
        """
        # ── the closed trigger vocabulary (fail-closed) ────────────────
        if trigger not in ("manual", "timer"):
            return {
                "armed": True,
                "dispatched": False,
                "trigger": str(trigger),
                "effective_mode": "",
                "scheduler_spawned": False,
                "authorised_by": "",
                "reason": reason,
                "requester": {
                    "instance_id": requester_instance_id,
                    "agent_id": requester_agent_id,
                },
                "verdict": self._verdict_view(self.evaluator.last_verdict),
                "sample": self._sample_view(self.sampler.last_sample),
                "result": (
                    f"refused: unknown trigger {trigger!r} (fail-closed) — "
                    "the closed vocabulary is {'manual','timer'}"
                ),
            }

        # ── the scheduler-spawn detection (service-side) ──────────────
        scheduler_spawned, spawn_view = self._scheduler_spawn_view(
            requester_instance_id
        )
        # The effective mode: a declared timer OR a scheduler-spawned
        # requester is the TIMER path (rule 6 + spacing + backoff bind).
        effective_mode = (
            "timer" if (trigger == "timer" or scheduler_spawned) else "manual"
        )

        # M15: NEVER run the tick (statvfs + a synchronous PG commit) on
        # the daemon event loop — offload it. W1: the mute is a CONTEXT
        # variable set before the offload; contextvars propagate into
        # the to_thread worker, so exactly THIS tick's consumer is muted —
        # a scheduled tick's own context is never muted.
        token = _MANUAL_TICK.set(True)
        try:
            sample = await asyncio.to_thread(self.sampler.tick)
        finally:
            _MANUAL_TICK.reset(token)
        samples = self.sampler.ring_snapshot()
        verdict = self.evaluator.evaluate(samples)
        census_res = self._stage_tree_census()
        # THE DRAIN-SAFE COUNT (FIX-1a) — the gate's RETIRE-eligible set.
        drainable_count = int(getattr(census_res, "count", 0) or 0)
        work_due = bool(verdict.sustained) or drainable_count >= 1
        liveness.publish(
            up=bool(
                self.sampler.running
                and self.sampler.last_sample is not None
            ),
            last_sample_age_s=self.sampler.last_sample_age_seconds(),
            sustained=bool(verdict.sustained),
            aged_stage_trees=drainable_count,
            work_due=work_due,
        )
        base = {
            "armed": True,
            "reason": reason,
            "requester": {
                "instance_id": requester_instance_id,
                "agent_id": requester_agent_id,
            },
            "trigger": str(trigger),
            "effective_mode": effective_mode,
            "scheduler_spawned": bool(scheduler_spawned),
            "spawn_view": spawn_view,
            "authorised_by": str(
                getattr(verdict, "authorised_by", "evaluator") or "evaluator"
            ),
            "verdict": self._verdict_view(verdict),
            "sample": self._sample_view(sample),
        }
        request_reason = (
            f"{trigger} run by {requester_agent_id or 'unknown'}: {reason}"
        )
        if not verdict.config_valid:
            # C3: a DEGRADED config is not a breach but it MUST be said
            # (rule 5) — the request path emits through the same follow-
            # through, whose first branch is the degraded alert. Nothing
            # is dispatched (fail-closed).
            follow = await self.follow_through(
                verdict,
                reason=request_reason,
                mode=effective_mode,
            )
            base.update(follow)
            base["dispatched"] = False
            base["result"] = (
                "config degraded (NEUTRAL): destructive trigger "
                f"fail-closed; alert fail-open — {verdict.reason}"
            )
            return base
        if str(getattr(verdict, "level", "none") or "none") == "none":
            # A non-breaching level. WHICH authorisation applies depends
            # on the EFFECTIVE MODE (never on the declared trigger alone):
            #
            # * TIMER (the hourly row / a scheduler-spawned requester):
            #   the timer path NEVER mints an operator override — the
            #   override is the MANUAL bypass. It asks ONE question — is
            #   WORK due? — and the answer is a MEASURED FACT (the
            #   DRAIN-SAFE count: the close gate's RETIRE-eligible stage
            #   trees >= 1, the M3a census). Drainable >= 1 -> the
            #   work-due mint (kind=stage-tree) -> follow_through
            #   (mode="timer"): rule 6 + the spacing gate + the backoff +
            #   the one-lane census ALL bind. Drainable == 0 -> REFUSE
            #   (report only): no mint, no anchor, no token, NOTHING
            #   dispatched. (FIX-1a: the count is the gate's verdict, NOT
            #   the age — a tree the gate KEEPs or REFUSEs never makes
            #   work due, so the hourly row stops waking for nothing.)
            # * MANUAL: the OVERRIDE mint (the evaluator stays the only
            #   authoriser) — UNCHANGED. It needs HONEST telemetry — a
            #   tick that produced NO sample has none, so it is refused
            #   (fail-closed, never a zero-valued override).
            if effective_mode == "timer":
                if drainable_count >= 1:
                    if sample is None:
                        # The house's fail-closed honesty rule (the same
                        # one the operator override obeys): a tick that
                        # produced NO sample has no telemetry, and the
                        # lane's commission would then carry a
                        # fabricated zero. No telemetry, no
                        # authorisation.
                        base["dispatched"] = False
                        base["result"] = (
                            "not authorised: no sample — the work-due "
                            "authorisation needs honest telemetry "
                            "(fail-closed)"
                        )
                        return base
                    # The REAL reading for the mint — the FRESH sample's
                    # own numbers (the verdict's value is only the
                    # fallback). NEVER None (the mint APIs are
                    # float/int-only) and NEVER a laundered 0.0.
                    measured_ratio, measured_avail, sampled_at = (
                        self._mint_reading(sample, verdict)
                    )
                    if measured_ratio is None or measured_avail is None:
                        base["dispatched"] = False
                        base["result"] = (
                            "not authorised: no measurement — the work-due "
                            "authorisation needs honest telemetry "
                            "(fail-closed)"
                        )
                        return base
                    work_verdict = self.evaluator.mint_work_due(
                        kind=KIND_STAGE_TREE,
                        aged_trees=drainable_count,
                        census_error=str(
                            getattr(census_res, "error", "") or ""
                        ),
                        used_ratio=measured_ratio,
                        avail_bytes=measured_avail,
                        sampled_at=sampled_at,
                    )
                    if work_verdict is None:
                        # REFUSED by the evaluator (aged_trees < 1 can
                        # never happen here — the mint is the ONLY
                        # authoriser and it says no).
                        base["dispatched"] = False
                        base["result"] = (
                            "refused: timer path — the work-due mint "
                            "refused (no aged stage trees); report only"
                        )
                        return base
                    verdict = work_verdict
                    base["verdict"] = self._verdict_view(verdict)
                    base["authorised_by"] = str(verdict.authorised_by)
                else:
                    # NO WORK DUE — the timer path dispatches NOTHING:
                    # no mint, no anchor, no token, no lane.
                    base["dispatched"] = False
                    base["result"] = (
                        "refused: timer path — no work due (no sustained "
                        "breach, no aged stage trees); report only"
                    )
                    return base
            else:
                if sample is None:
                    base["dispatched"] = False
                    base["result"] = (
                        "not authorised: no sample — the operator override "
                        "needs honest telemetry (fail-closed)"
                    )
                    return base
                # The REAL reading for the mint — the FRESH sample's own
                # numbers (the verdict's value is only the fallback).
                # NEVER None (the override mint is float/int-only) and
                # NEVER a laundered 0.0.
                measured_ratio, measured_avail, sampled_at = (
                    self._mint_reading(sample, verdict)
                )
                if measured_ratio is None or measured_avail is None:
                    base["dispatched"] = False
                    base["result"] = (
                        "not authorised: no measurement — the operator "
                        "override needs honest telemetry (fail-closed)"
                    )
                    return base
                verdict = self.evaluator.mint_operator_override(
                    used_ratio=measured_ratio,
                    avail_bytes=measured_avail,
                    sampled_at=sampled_at,
                )
                base["verdict"] = self._verdict_view(verdict)
                base["authorised_by"] = str(verdict.authorised_by)
        follow = await self.follow_through(
            verdict, reason=request_reason, mode=effective_mode
        )
        base.update(follow)
        base["authorised_by"] = str(
            getattr(verdict, "authorised_by", "evaluator") or "evaluator"
        )
        return base

    def _scheduler_spawn_view(
        self, requester_instance_id: str
    ) -> tuple[bool, dict]:
        """Is the requester a SCHEDULER-SPAWNED instance? (design §§2)

        The PRIMARY signal is the instance row's own dispatch intent
        (``instances.metadata["dispatch_intent"]``, written at spawn
        time): ``kind == "schedule-fire"`` AND
        ``reason == "scheduler-new-instance"``.

        The SECONDARY signal is INFORMATIONAL only: the intent's key
        (``scheduler:<source_id>:slot:<execution_id>``) is resolved
        against the source row's ``config["system_key"]`` — the row is
        the disk-watchdog backstop when that key equals
        ``"disk_watchdog_backstop_v1"``. The secondary signal NEVER
        changes the decision (applying timer rules to any scheduled wake
        is never wrong — it only makes the path stricter).

        An UNREADABLE instance row or an absent intent ⇒ NOT
        scheduler-spawned (the declared trigger is honoured).
        """
        view: dict = {
            "detected": False,
            "source": "",
            "system_key": "",
            "is_backstop_row": False,
        }
        if not requester_instance_id:
            return False, view
        repo = getattr(self.manager, "_instance_repository", None)
        if repo is None:
            return False, view
        try:
            row = repo.get(requester_instance_id)
        except Exception:  # noqa: BLE001 — an unreadable row is UNKNOWN
            logger.warning(
                "[disk-watchdog] requester instance read FAILED (%s) — the "
                "declared trigger is honoured",
                requester_instance_id,
                exc_info=True,
            )
            return False, view
        if row is None:
            return False, view
        metadata = getattr(row, "instance_metadata", None) or {}
        try:
            intent = metadata.get("dispatch_intent") or {}
        except Exception:  # noqa: BLE001 — a broken metadata read is UNKNOWN
            return False, view
        if not isinstance(intent, dict):
            return False, view
        view["source"] = str(intent.get("kind") or "")
        view["system_key"] = str(intent.get("key") or "")
        detected = bool(
            intent.get("kind") == "schedule-fire"
            and intent.get("reason") == "scheduler-new-instance"
        )
        view["detected"] = detected
        if detected:
            view["is_backstop_row"] = self._is_backstop_intent_key(
                str(intent.get("key") or "")
            )
        return detected, view

    def _is_backstop_intent_key(self, intent_key: str) -> bool:
        """Is the scheduler intent's key the BACKSTOP row's? (informational)

        The intent key is ``scheduler:<source_id>:slot:<execution_id>``;
        the source row's ``config["system_key"]`` names the member. An
        unreadable source row ⇒ False (the caller treats the instance as
        scheduler-spawned anyway — timer rules are never wrong).
        """
        parts = str(intent_key or "").split(":")
        if len(parts) < 4 or parts[0] != "scheduler":
            return False
        source_id = parts[1]
        repo = getattr(self.manager, "_source_repository", None)
        if repo is None:
            return False
        getter = getattr(repo, "get_source_config", None)
        if not callable(getter):
            return False
        try:
            row = getter(source_id)
        except Exception:  # noqa: BLE001 — UNKNOWN ⇒ not confirmed
            logger.warning(
                "[disk-watchdog] scheduler source row read FAILED "
                "(source_id=%s) — the backstop confirmation is unknown",
                source_id,
                exc_info=True,
            )
            return False
        if row is None:
            return False
        config = getattr(row, "config", None) or {}
        try:
            system_key = str(config.get("system_key") or "")
        except Exception:  # noqa: BLE001 — UNKNOWN ⇒ not confirmed
            return False
        return system_key == BACKSTOP_SYSTEM_KEY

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
        """The read-only status surface (every agent).

        disk-cleanup-v2 §11: the view also carries the anti-runaway
        SPACING state, the post-void backoff, the owner-tap switches and
        the critical-notice ledger — so an operator can see WHY a
        dispatch is barred without reading the DB.
        """
        verdict = self.evaluator.last_verdict
        census, census_error = self.fences.census_live_by_kind()
        population = self.fences.population()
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
        aged_view = self._aged_stage_trees_view()
        # M3b: the WORK-DUE fact the backstop seat reads before it asks
        # for a timer run — a sustained breach OR a DRAINABLE stage tree
        # (the close gate's RETIRE-eligible set, >= 1). It is the SAME OR
        # formula the liveness gauge publishes (one truth, two readers).
        work_due = bool(
            verdict is not None and getattr(verdict, "sustained", False)
        ) or int(aged_view.get("count", 0) or 0) >= 1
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
            "spacing": self._spacing_view(population),
            "post_void_backoff_until": self._post_void_backoff_until(
                population
            ),
            "owner_tap": {
                "enabled": bool(self.config.owner_notice_enabled),
                "size_floor_bytes": int(self.config.owner_size_floor_bytes),
            },
            "deleted_open": self._last_deleted_open,
            "aged_stage_trees": aged_view,
            # M3b: the work-due fact (a sustained breach OR an aged
            # stage tree) — the backstop seat's ONE gate before it asks
            # for a timer run.
            "work_due": work_due,
            "critical_notice": self._critical_notice_view(population),
            "watchers": self._watchers_view(),
            "backstop_schedule_id": self._backstop_source_id,
            "backstop_label": BACKSTOP_LABEL,
            "armed_at": self._armed_at,
            "authoriser": (
                "THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a "
                "reclaim dispatch; the CLI detector is suppress-only"
            ),
        }

    @property
    def last_stage_tree_census(self) -> Any:
        """The cached stage-tree census (read-only view)."""
        return getattr(self, "_last_stage_tree_census", None)

    def _aged_stage_trees_view(self) -> dict:
        """The stage-tree census view (M3a): bounded to 32 members.

        ``count`` is the DRAIN-SAFE count (the close gate's
        RETIRE-eligible set — the work-due fact). ``aged_count`` is the
        age-only count (informational) and ``refused`` carries the
        RECORDED members the gate KEPT or REFUSED (path, age, verdict,
        the gate's reason) — the lane is not retried for them.
        """
        res = getattr(self, "_last_stage_tree_census", None)
        if res is None:
            try:
                res = self._stage_tree_census()
            except Exception:  # noqa: BLE001
                res = None
        if res is None:
            return {"count": 0, "enabled": False, "error": "unavailable", "members": []}
        members = []
        for m in list(getattr(res, "members", ()) or [])[:32]:
            members.append(
                {
                    "path": getattr(m, "path", ""),
                    "tip": getattr(m, "tip", ""),
                    "commit_age_h": getattr(m, "commit_age_h", 0.0),
                }
            )
        refused = []
        for r in list(getattr(res, "refused", ()) or [])[:32]:
            refused.append(
                {
                    "path": getattr(r, "path", ""),
                    "verdict": getattr(r, "verdict", ""),
                    "reason": getattr(r, "reason", ""),
                    "commit_age_h": getattr(r, "commit_age_h", 0.0),
                }
            )
        return {
            "count": int(getattr(res, "count", 0) or 0),
            "aged_count": int(getattr(res, "aged_count", 0) or 0),
            "enabled": bool(getattr(res, "enabled", True)),
            "error": getattr(res, "error", None),
            "eligibility_error": getattr(res, "eligibility_error", ""),
            "eligibility_stale": bool(getattr(res, "eligibility_stale", False)),
            "members": members,
            "refused": refused,
        }

    def _spacing_view(self, population: str) -> dict:
        """The anti-runaway lane-state view (design §4/§11).

        ``in_backoff`` is TRUE when the gate is closed AND the last lane
        was not productive (a productive lane only re-arms the minimum
        spacing). A read failure yields the defaults (no deadline) —
        rule 6 / rule 3 still govern.
        """
        try:
            state = lane_state.read_state(self.engine, population)
        except Exception:  # noqa: BLE001 — the status view never raises
            logger.warning(
                "[disk-watchdog] lane-state read failed — status defaults",
                exc_info=True,
            )
            state = lane_state.LaneState(population=population)
        try:
            reason = lane_state.gate_reason(state)
            backoff_iso, spacing_iso = lane_state.effective_deadline(state)
        except Exception:  # noqa: BLE001 — the status view never raises
            logger.warning(
                "[disk-watchdog] lane-state view failed — status defaults",
                exc_info=True,
            )
            reason, backoff_iso, spacing_iso = None, "", ""
        try:
            void_streak_cap = int(
                getattr(self.fences._config, "void_streak_cap", 3) or 0
            )
            void_streak_cap_engaged = (
                self.fences._void_streak_cap_reason(mode="auto") is not None
            )
        except Exception:  # noqa: BLE001 — the status view never raises
            logger.warning(
                "[disk-watchdog] void-streak cap view failed — defaults",
                exc_info=True,
            )
            void_streak_cap = 3
            void_streak_cap_engaged = False
        return {
            "consecutive_noop_lanes": int(state.consecutive_noop_lanes or 0),
            "last_outcome": str(state.last_outcome or "unknown"),
            "last_reclaimed_bytes": int(state.last_reclaimed_bytes or 0),
            "next_auto_dispatch_at": str(state.next_auto_dispatch_at or ""),
            "in_backoff": bool(
                reason is not None and state.last_outcome != "productive"
            ),
            "backoff_remaining_s": self._seconds_left(backoff_iso),
            "min_spacing_remaining_s": self._seconds_left(spacing_iso),
            "reason": reason or "",
            "void_streak_cap": void_streak_cap,
            "void_streak_cap_engaged": bool(void_streak_cap_engaged),
        }

    def _post_void_backoff_until(self, population: str) -> str | None:
        """The post-void backoff's until-stamp (None = no backoff).

        The MANUAL path bypasses the backoff — the status view still
        SHOWS it (leader ruling 2), so an operator sees why the next
        automatic dispatch is barred.
        """
        try:
            return storage.backoff_until(self.engine, population)
        except Exception:  # noqa: BLE001 — the status view never raises
            logger.warning(
                "[disk-watchdog] backoff read failed — status default",
                exc_info=True,
            )
            return None

    def _critical_notice_view(self, population: str) -> dict:
        """The critical human alert's durable ledger view.

        ``last_notified_at`` / ``next_eligible_at`` (the 6 h window's
        end) — both empty when no notice was ever recorded.
        """
        try:
            notice = storage.latest_notice(
                self.engine, kind="critical_human", population=population
            )
        except Exception:  # noqa: BLE001 — the status view never raises
            logger.warning(
                "[disk-watchdog] notice read failed — status default",
                exc_info=True,
            )
            return {"last_notified_at": "", "next_eligible_at": ""}
        if notice is None:
            return {"last_notified_at": "", "next_eligible_at": ""}
        last = str(getattr(notice, "notified_at", "") or "")
        interval = CRITICAL_NOTICE_INTERVAL_S
        try:
            from .human_alert import ALERT_INTERVAL_S as _interval

            interval = float(_interval)
        except Exception:  # noqa: BLE001 — the mirror constant stands
            pass
        next_eligible = ""
        if last:
            try:
                stamp = datetime.fromisoformat(last)
                if stamp.tzinfo:
                    stamp = stamp.replace(tzinfo=None)
                next_eligible = (
                    stamp + timedelta(seconds=interval)
                ).isoformat()
            except (TypeError, ValueError):
                next_eligible = ""
        return {
            "last_notified_at": last,
            "next_eligible_at": next_eligible,
        }

    @staticmethod
    def _seconds_left(iso: str) -> int:
        """Seconds left until an ISO deadline (0 when empty or past)."""
        if not iso:
            return 0
        try:
            until = datetime.fromisoformat(str(iso))
        except (TypeError, ValueError):
            return 0
        if until.tzinfo:
            until = until.replace(tzinfo=None)
        try:
            now = datetime.fromisoformat(storage.now_iso())
        except (TypeError, ValueError):
            return 0
        delta = (until - now).total_seconds()
        return int(delta) if delta > 0 else 0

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

        THE SHAPE IS THE REGISTRY'S (member #1)
        ----------------------------------------
        The row's label, system key, condition and payload are DEFINED
        in the code-owned SYSTEM SCHEDULE registry
        (``daemon/services/system_schedules/registry.py`` — the
        ``disk_watchdog_backstop_v1`` member); the ENSURE mechanics live
        in its boot seeder (``.../seeder.py``). This method is the
        watchdog's thin DELEGATION: it asks the seeder to ensure member
        #1 and then applies the ALERTING posture the watchdog owns
        (rule 5 — a refused mint or a failed start is REPORTED, never
        log-only). The boot seeder runs the SAME ensure for EVERY
        member on ANY install, so the row converges whether or not the
        watchdog is armed.
        """
        outcome = await _ensure_system_schedule(
            self.manager, _SYSTEM_SCHEDULE_MEMBER, start=True
        )
        self._backstop_source_id = outcome.source_id

        if outcome.action == _SEEDER_ACTION_REFUSED_UNREADABLE:
            # M12: UNREADABLE is NOT "no backstop" — minting now could
            # produce TWO hourly rows. The seeder refused; SAY it.
            logger.error(
                "[disk-watchdog] backstop identity scan UNREADABLE — "
                "REFUSING to mint a second row (the existing backstop is "
                "presumed live)"
            )
            measured_ratio, measured_avail, sampled_at = (
                self._current_reading()
            )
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
                used_ratio=measured_ratio,
                avail_bytes=measured_avail,
                sampled_at=sampled_at,
                payload={"action": "mint-refused-scan-unreadable"},
                cfg=self.config,
                room_key=ROOM_KEY_HEALTH,
            )
            return self._backstop_source_id

        if outcome.source_id and not outcome.started:
            # The row exists and is durable (status='starting' — the next
            # boot starts it), but it is NOT running now: say so (the
            # ONE alert helper for both failure shapes).
            await self.alert_backstop_start_failed(
                outcome.source_id,
                context=outcome.context or outcome.action,
                error=outcome.detail or None,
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
            measured_ratio, measured_avail, sampled_at = (
                self._current_reading()
            )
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
                used_ratio=measured_ratio,
                avail_bytes=measured_avail,
                sampled_at=sampled_at,
                payload={
                    "source_id": source_id,
                    "context": context,
                    "error": error,
                    "durable": "status=starting, autostart=True",
                },
                cfg=self.config,
                room_key=ROOM_KEY_HEALTH,
            )
        except Exception:  # noqa: BLE001 — alerting is fail-open
            logger.exception(
                "[disk-watchdog] backstop start-failure alert failed"
            )

    async def _reset_backstop_status(self, repo: Any, source_id: str | None) -> None:
        """W-5: persist a non-stopped status so the BOOT FILTER starts
        the row. The repository mints ``status='stopped'`` and the boot
        filter skips stopped rows — a failed immediate start would
        otherwise make "ensured" durable-false.

        The mechanics now live in the SYSTEM SCHEDULE seeder (the generic
        class); this thin delegate keeps the service's own call shape.
        """
        await _seed_reset_status(repo, source_id)

    def _find_system_row(self, repo: Any) -> Any | None:
        """The LIVE backstop row by SYSTEM IDENTITY (config ``system_key``).

        C2: identity is the config key, NEVER the human label — a rename
        (or a foreign row squatting the label) must not be able to
        shadow, duplicate, or hijack the protected backstop.

        The scan itself is the SEEDER's generic identity scan (one
        implementation for every system schedule member); this delegate
        keeps the service's own call shape.
        """
        return _find_system_row_by_key(repo, BACKSTOP_SYSTEM_KEY)

    def _find_live_row(self, repo: Any, label: str) -> Any | None:
        """The live row owning ``label`` (the namespace scan, paged).

        USED ONLY to detect a LABEL SQUATTER before minting (C2) — the
        backstop identity itself is ``_find_system_row``.
        """
        return _find_label_holder(repo, label)

    # ── alerts helper ───────────────────────────────────────────────────

    def _current_reading(self) -> tuple[float | None, int | None, str | None]:
        """The sampler's CURRENT REAL READING — ``(ratio, avail, sampled_at)``.

        ONE helper for every notice that IS about disk state: it reads
        the sampler's newest sample (``self.sampler.last_sample``) and
        returns ``(None, None, None)`` when there is NO sample.

        The THIRD element is the reading's ABSOLUTE stamp (the sample's
        own ``ts``) — THE SOURCE OF THE AGE: a notice that carries a
        reading must also carry HOW OLD that reading is (a bare number
        could be seconds old or hours old).  It is NEVER a computed age
        (an age describes the moment it was taken, not the moment it is
        read).

        House rule ``watchdog-01-zero-sample-is-no-sample``: a
        ``0.0000``/``0B`` pair is an EMPTY read, NEVER a healthy volume
        (0.0 is the SHAPE of a clean reading).  A notice that carries no
        measurement says so EXPLICITLY (None) — it never launders an
        absent reading into a zero that would render as a healthy volume.
        """
        sample = getattr(self.sampler, "last_sample", None)
        if sample is None:
            return None, None, None
        ratio = getattr(sample, "used_ratio", None)
        avail = getattr(sample, "avail_bytes", None)
        if ratio is None or avail is None:
            return None, None, None
        try:
            return float(ratio), int(avail), _sample_stamp(sample)
        except (TypeError, ValueError):  # noqa: BLE001 — an unreadable
            return None, None, None  # reading is NO reading, never a zero

    def _now_epoch(self) -> float:
        """The service's wall clock (the "now" an age is derived from).

        It is the same source the alerter's default clock uses, so the
        service's own wording and the alerter's rendered body describe
        ONE reading with ONE age.  It is a separate attribute so a test
        can pin it.
        """
        return float(self._clock())

    def _measurement_age_fragment(self, sampled_at: str | None) -> str:
        """The measured-age fragment for the service's OWN wording.

        THE SAME vocabulary the alerter renders (one helper, one truth):
        the age is derived AT RENDER TIME from the reading's ABSOLUTE
        stamp, so the wording never prints a bare number that could be
        minutes or hours old.  An unknown age is SAID (never read as
        current).
        """
        from .alerts import derive_measurement_age

        fragment, _stale = derive_measurement_age(
            sampled_at, now_epoch=self._now_epoch(), cfg=self.config
        )
        return fragment

    def _mint_reading(
        self, sample: Sample | None, verdict: ReclaimVerdict | None
    ) -> tuple[float | None, int | None, str | None]:
        """The REAL reading a MINT must carry — the fresh SAMPLE first.

        ``(ratio, avail, sampled_at)``: the verdict's value is only the
        FALLBACK (the verdict may predate the fresh tick).  NEVER a
        fabricated zero and NEVER a None handed to a float-only mint API:
        a missing measurement is refused by the caller (fail-closed),
        not laundered.

        The stamp is the ABSOLUTE stamp of the reading that is actually
        carried: the fresh sample's own ``ts`` (the normal case), or the
        verdict's stamp when the verdict's reading is the fallback.  It
        is NEVER a computed age.
        """
        if sample is not None:
            ratio = getattr(sample, "used_ratio", None)
            avail = getattr(sample, "avail_bytes", None)
            if ratio is not None and avail is not None:
                try:
                    return float(ratio), int(avail), _sample_stamp(sample)
                except (TypeError, ValueError):  # noqa: BLE001 — unreadable
                    return None, None, None
        ratio = getattr(verdict, "used_ratio", None)
        avail = getattr(verdict, "avail_bytes", None)
        if ratio is None or avail is None:
            return None, None, None
        try:
            return (
                float(ratio),
                int(avail),
                str(getattr(verdict, "sampled_at", "") or "") or None,
            )
        except (TypeError, ValueError):  # noqa: BLE001 — an unreadable
            return None, None, None  # reading is NO reading, never a zero

    async def _alert_once(
        self, *, key: tuple, severity: str, state: str, text: str,
        used_ratio: float | None, avail_bytes: int | None, payload: dict,
        cfg: WatchdogConfig,
        room_key: str | None = None, room_state: str | None = None,
        room_mute: bool = False,
        sampled_at: str | None = None,
    ) -> None:
        """Emit an alert with a bounded PER-KEY dedupe (repeated
        identical refusals alert once per key per ``REFUSAL_DEDUPE_S``).

        A single key slot (the old shape) let alternating keys alert on
        every tick — each key now owns its own timestamp, and the map
        is capped at ``ALERT_DEDUPE_CAP`` (oldest dropped first).

        The dedupe governs the ROW (unchanged, disk-watchdog v2.1). The
        three ``room_*`` arguments pass straight through to the alerter's
        STATE-CHANGE GATE — they never affect the row, the anomaly
        ledger or the watcher fan-out.

        NO MEASUREMENT IS A FIRST-CLASS STATE: ``used_ratio`` /
        ``avail_bytes`` may be ``None`` — the notice then carries NO disk
        reading and the alerter renders it EXPLICITLY (never a fake
        ``0.0000``/``0B`` pair that would read as a healthy volume).

        ``sampled_at`` is the ABSOLUTE stamp of the reading THIS notice
        carries (the sample's own naive-UTC ISO-8601 ``ts``): it is what
        makes the rendered age honest — the age is derived AT RENDER TIME
        from the stamp, so a notice says how old its reading is instead of
        printing a bare number that could be minutes or hours old.  A
        no-measurement notice carries NO stamp (the absence stays
        absent).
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
            room_key=room_key,
            room_state=room_state,
            room_mute=room_mute,
            sampled_at=sampled_at,
        )

    def _maybe_alert_level_transition(self, verdict: ReclaimVerdict) -> None:
        """Say a verdict LEVEL transition in the room — none → cap →
        critical → back (disk-watchdog v2.1).

        Called from ``_on_sample`` right after a successful evaluate,
        before the follow-through. The FIRST observation only records
        the level (no emission — a boot is not a transition); a CHANGE
        emits once, keyed by the new level and the stamp (never deduped
        away by the row window), severity ``critical`` for the critical
        level else ``caution``, state ``resolved`` when the level came
        back to ``none`` else ``firing``. The room state is the new
        level (``room_key="verdict"``): the room hears the transition
        itself, never a repeat of it. The hand-off never raises out of
        the tick.

        A NO-MEASUREMENT verdict is a LOUD FAILURE STATE: the measured
        fields render NO number at all (a "0.0% used, 0B avail" reading
        would read as healthy AND as disk-full).  The MEASURED wording
        keeps the historical formula AND carries the reading's AGE (a
        bare percentage could be seconds old or hours old — the age is
        derived AT RENDER TIME from the verdict's ABSOLUTE stamp, through
        the SAME vocabulary the alerter renders).
        """
        new_level = str(getattr(verdict, "level", "none") or "none")
        old_level = self._last_alert_level
        self._last_alert_level = new_level
        if old_level is None or old_level == new_level:
            return
        if verdict.used_ratio is None or verdict.avail_bytes is None:
            measurement_text = (
                "NO MEASUREMENT (the watchdog is BLIND — no disk reading "
                "for this verdict; NOT a healthy zero)"
            )
        else:
            measurement_text = (
                f"{verdict.used_ratio * 100:.1f}% used, "
                f"{verdict.avail_bytes}B avail "
                f"{self._measurement_age_fragment(verdict.sampled_at)}"
            )
        try:
            self._hand_off(
                self._alert_once(
                    key=("verdict_level", new_level, storage.now_iso()),
                    severity=(
                        "critical" if new_level == "critical" else "caution"
                    ),
                    state=("resolved" if new_level == "none" else "firing"),
                    text=(
                        f"disk watchdog verdict {old_level} → {new_level} — "
                        f"{measurement_text}"
                    ),
                    used_ratio=verdict.used_ratio,
                    avail_bytes=verdict.avail_bytes,
                    sampled_at=verdict.sampled_at,
                    payload={"level_from": old_level, "level_to": new_level},
                    cfg=self.config,
                    room_key=ROOM_KEY_VERDICT,
                    room_state=new_level,
                )
            )
        except Exception:  # noqa: BLE001 — the tick never dies here
            logger.warning(
                "[disk-watchdog] verdict-level transition hand-off FAILED",
                exc_info=True,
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
        from .alerts import derive_measurement_age, measurement_age_seconds

        # THE READING'S AGE IS PART OF THE FACT (house rule): this view
        # printed ``used_ratio``/``avail_bytes`` BARE and DROPPED the
        # verdict's own ``sampled_at`` — a reader of the view ALONE
        # could not tell a stale reading from a current one.  The age and
        # the staleness are derived AT RENDER TIME from the reading's
        # ABSOLUTE stamp, with the service's OWN config (the same bound
        # the alerter uses) and the service's OWN clock.
        now_epoch = self._now_epoch()
        sampled_at = getattr(verdict, "sampled_at", None)
        sampled_at = str(sampled_at) if sampled_at else None
        # A verdict with NO MEASUREMENT carries NO reading: its age is
        # UNKNOWN (fail-closed), whatever stamp it may carry.
        measured = verdict.used_ratio is not None
        age_stamp = sampled_at if measured else None
        fragment, stale = derive_measurement_age(
            age_stamp, now_epoch=now_epoch, cfg=self.config
        )
        age_s = measurement_age_seconds(age_stamp, now_epoch=now_epoch)
        if age_s is None:
            # An UNKNOWN age is never read as current (fail-closed).
            stale = True
        raw_reason = "" if verdict.reason is None else str(verdict.reason)
        return {
            "sustained": verdict.sustained,
            "ratio_breach": verdict.ratio_breach,
            "avail_breach": verdict.avail_breach,
            "relay": verdict.relay,
            "used_ratio": verdict.used_ratio,
            "avail_bytes": verdict.avail_bytes,
            # The RAW verdict reason, PLUS the RENDER-TIME age fragment:
            # the view never presents a reading as current.  The
            # verdict's own reason is untouched — the APPEND happens
            # here, at the view.
            "reason": f"{raw_reason} {fragment}" if raw_reason else fragment,
            "config_valid": verdict.config_valid,
            "authorised": verdict.authorised,
            "issued_at_epoch": verdict.issued_at_epoch,
            # disk-cleanup-v2 §1/§11: the LEVEL model — "none" | "cap" |
            # "critical" (or "below-cap" for the operator override and
            # "work-due" for the timer path's measured work-due mint) —
            # the CRITICAL leg's own flag and WHO authorised the verdict.
            "level": str(getattr(verdict, "level", "none") or "none"),
            "critical": bool(getattr(verdict, "critical", False)),
            "authorised_by": str(
                getattr(verdict, "authorised_by", "evaluator") or "evaluator"
            ),
            # M3b: the WORK-DUE leg's own flag (a measured fact, not a
            # breach and not an operator override).
            "work_due": bool(getattr(verdict, "work_due", False)),
            # ── THE MEASUREMENT'S AGE (ADDITIVE — nothing above was
            # removed or renamed; ``reason`` is the ONE mandated VALUE
            # change — it carries the age fragment) ──
            # The reading's ABSOLUTE stamp (the source of the age).
            "sampled_at": sampled_at,
            # The age in SECONDS — machine-readable (None = UNKNOWN).
            "measurement_age_s": age_s,
            # The staleness flag — True when the age is UNKNOWN or past
            # the bound (fail-closed: unknown never reads as current).
            "measurement_stale": bool(stale),
        }

    def _watchers_view(self) -> dict:
        try:
            rows = storage.active_watchers(self.engine)
            return {"active": len(rows)}
        except Exception:  # noqa: BLE001
            return {"active": 0, "error": "roster read failed"}
