"""Scheduler adapter for triggering agents on schedule.

## DST semantics (ADR-008, pinned by phase-1 §Task 8)

The scheduler delegates DST handling to ``croniter>=3.0.0`` (pinned in
``pyproject.toml:25``) for the **cron path**. For the **one-shot path**,
naive local times are anchored via the canonical
:func:`daemon.util.tz.anchor_local_to_utc` helper (architecture §4.2;
phase-1 §Task 9) — aware→trust, fold→0 (first occurrence), gap→shift
forward + warning. One DST rule for the whole feature: croniter's
documented default (skip-the-gap on spring-forward, first-occurrence on
fall-back ambiguity).

For daily/weekly cron schedules, the schedule key is interpreted in the
schedule's ``timezone`` (existing config key, read at ``__init__``
lines ~121–126); croniter returns the next fire as an aware datetime.

**Spring-forward gap** (e.g. America/New_York 02:30 on the day DST
starts): croniter skips the gap and fires at the next valid local time
(e.g. 03:30 EDT). Naive one-shot anchor: shifts forward by the gap and
emits a loud ``shifted-forward from nonexistent local time ... (gap)``
warning at the adapter boundary.

**Fall-back ambiguity** (e.g. America/New_York 01:30 on the day DST
ends): croniter picks the first occurrence (EDT, UTC-4). Naive one-shot
anchor: uses ``fold=0`` — the pre-DST offset, matching croniter's
default; one semantic across both paths.

Phase-5 tests ``TestDstSemantics`` parameterize over BOTH paths (cron
+ one-shot anchor) and assert this documented behavior. No
``pytest.skip``.

See ``.agents/shared/planning/scheduled-tasks/decisions.md`` ADR-008 and
``architecture-recommendation.md`` §4 for the full rationale.

## Phase-1 D4 idempotency contract (ADR-004) — slot-stable key

A ONE-TIME fire (a chain row is a one-time fire with a ``chain`` block)
emits the SLOT-STABLE key
``scheduler:{source_id}:slot:{run_at.isoformat()}`` to
``enqueue_message_job``.  The slot is the instant the fire is
SUPPOSED to occupy — never the per-fire ``execution_id``.

At-most-once for a one-shot/chain fire is enforced by THREE cooperating
mechanisms, and the key is only the first of them:

  * the SLOT-STABLE KEY collapses a RE-FIRE of the same slot onto the
    PRIOR JobItem while that row is still LIVE — a post-outage restart,
    the boot guard's deliberate past-due auto-fire
    (``past_run_at_left_for_auto_fire``), an adapter reconstruction on a
    schedule update.  The substrate's partial UNIQUE index turns the
    second submit into a GENUINE dedup hit, so the second delivery
    never happens;
  * the F1(b) COMPENSATION (``classify_dedup_outcome`` +
    ``compensate_dedup_hit``) reconciles the TERMINAL/masquerade case:
    when the prior JobItem is already DONE/DEAD the substrate's terminal
    fallback re-inserts a FRESH row under a synthetic key suffix.  The
    widened classifier sees that masquerade and the compensation cancels
    the phantom prelude (Task + MessageQueue) AND the orphan fallback
    JobItem — so the net result is ONE delivered chain, not the
    adjudicated wedge (6105e198: the prelude pair sat for 11m19s);
  * the D3 lateness cap (``one_shot_max_lateness_seconds``) is an
    OPTIONAL operator backstop for a past-due one-shot — it is NOT the
    at-most-once authority (the cap is unset/None by default).

The ``execution_id`` is still minted per fire: it is the TELEMETRY /
RECEIPT correlation id (the ``schedule_executions`` audit rows, the
callbacks, the logs).  It is deliberately NOT part of the key — the
chain re-arm / source-disable write commits AFTER the delivery, so a
crash in that window replays the SAME slot on the next boot, and a
PER-EXECUTION key would mint a FRESH key for that replay — a fresh key
means a fresh JobItem, i.e. a SECOND delivery of the same one-shot.

RECURRING fires (cron / interval) emit NO slot-stable idempotency key
(for cron, a timing slot is tracked separately, never encoded in a key):
each fire legitimately mints a fresh JobItem (a constant key across
recurring fires would collapse the whole schedule into one row —
silent schedule death).

The deferred twin is generation-scoped and namespaced
(``scheduler:{sid}:deferred[:{run_at}]:v{gen}``) — never colliding with
the direct key; its within-generation stability is the DEC-18 marker-miss
latch.

## Phase-1 D3 lateness cap (ADR-003)

When a one-shot's ``run_at`` is past-due beyond
``SchedulingConfig.one_shot_max_lateness_seconds``, the adapter writes a
``schedule_executions`` row with ``status='skipped'`` and
``error_message='past_lateness_cap: lateness={X}s, cap={Y}s'`` and does
NOT dispatch a JobItem. The schedule remains armed (NOT disabled) so the
operator can update ``run_at`` and re-fire.

MODULE-BAND RATIONALE (tidier fix pass 2026-11-22, 3220 lines at the tip;
the band was crossed IN-RANGE at 2992 → 3208):
this adapter crossed the >3000 band IN-RANGE with no
rationale on record.  It hosts THREE concerns.  (1) The DST / ADR
semantics — the croniter-delegated cron path and the naive one-shot
anchor, which MUST share one DST rule (the module docstring above IS
that contract).  (2) The one-shot IDEMPOTENCY + LATENESS-CAP contract
(ADR-004 / ADR-003) — the idempotency key is the SLOT key derived from
``self._run_at`` (``scheduler:{source_id}:slot:{run_at.isoformat()}``),
NEVER from ``next_trigger`` and NEVER from the per-fire
``execution_id``, and a past-due one-shot beyond the lateness cap is
SKIPPED, not dispatched.  (3) The CENTRAL MAINTENANCE chain re-arm
seam (BR-4) — the consuming fire mints the next week's instant and
rewrites the row's config.

Concern (3) IS EXTRACTABLE: the chain re-arm is ONE method
(``_rearm_chain_row``) plus its marker, and since this pass it delegates
the config construction to the seeder
(``daemon.repositories.source.maintenance_seed.refresh_chain_keys``) —
so it can move to its own adapter module without touching the DST
semantics or the idempotency/lateness contracts.  Concerns (1) and (2)
are NOT separable from the adapter's core — they ARE the adapter's
contract.  The (3) extraction is DEFERRED to a post-staging refactor;
this pass records the rationale only.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Callable, Awaitable
from croniter import croniter
from croniter import CroniterBadCronError

from ..base import (
    IncomingMessage,
    MessageSourceAdapter,
    OutgoingMessage,
    SourceConfig,
    SourceStatus,
)
from daemon.constants import (
    SCHEDULER_SEMAPHORE_TIMEOUT_S,
    SCHEDULER_MANUAL_SEMAPHORE_TIMEOUT_S,
    SCHEDULER_GRACE_PERIOD_S,
    SCHEDULER_ERROR_RETRY_S,
    SCHEDULER_DRAIN_CHECK_S,
    SCHEDULER_DEFAULT_MAX_CONCURRENT,
    SCHEDULER_DEFAULT_PRIORITY,
)
from daemon.models import SchedulerInstanceMode
from daemon.repositories.instance.models import InstanceStatus
from daemon.repositories.message_queue.models import MessageStatus
from daemon.repositories.source.maintenance_seed import refresh_chain_keys
from daemon.repositories.source.models import ExecutionStatus
from daemon.repositories.task.models import TaskStatus
from daemon.registry import get_registry
from daemon.sources.mapper import BoundCallerRefusal
from daemon.services.dispatch_intent import build_intent, key_for_schedule
from daemon.services.mission_record_service import (
    _mode_is_off,
    resolve_or_mint_fail_open,
    scheduler_mint_extension_enabled,
)
from daemon.services import schedule_fire_notify as _schedule_fire_notify_mod
from daemon.services import schedule_fire_watch as _schedule_fire_watch_mod

if TYPE_CHECKING:
    from daemon.manager import InstanceManager
    from daemon.repositories.instance.repository import SQLModelInstanceRepository
    from daemon.services.job_queue_service import JobQueueService
    from daemon.repositories.source.repository import SourceRepository as SourceRepositoryType

logger = logging.getLogger(__name__)

#: Sentinel: a Task lookup that RAISED (the DB did not answer).  It is
#: NOT the same as "no Task exists" (W3) — the breach handler must not
#: read an unknown as "nothing is in flight" (that would write a FALSE
#: failed row for a possibly-live delivery).
_TASK_LOOKUP_FAILED = object()

#: Sentinel: a LIVENESS read that RAISED (the DB did not answer).  Same
#: discipline as ``_TASK_LOOKUP_FAILED`` and the SAME consequence: an
#: unknown liveness is NOT "not live" — treating it as a confident
#: negative would skip the coalescing and open a FRESH GENERATION while
#: the pending delivery may still be live (a second live delivery).
_LIVENESS_UNKNOWN = object()

#: Prefix of every minted DEFERRED execution id — the substitution marker
#: distinguishing a deferred audit row from a direct dispatch's id (the
#: ``_deferred_metadata`` W4 contract: the metadata carries THIS minted id,
#: never the busy fire's own).
_DEFERRED_EXECUTION_ID_PREFIX = "deferred-"


def _scheduler_direct_idempotency_key(source_id: str, run_at_iso: str) -> str:
    """R1 (fix/post-outage-recovery b2): the SLOT-STABLE dedup key.

    The key names the SLOT the fire is supposed to occupy — the scheduled
    instant — and NEVER the per-fire ``execution_id``:

        scheduler:{source_id}:slot:{run_at.isoformat()}

    WHY SLOT-STABLE (the crash window this closes): the chain re-arm /
    source-disable write commits AFTER the delivery (the fire emits, the
    consumption check runs, the re-arm rewrites the row), so a crash in
    that window replays the SAME slot on the next boot — the boot guard
    deliberately leaves a past-due ``run_at`` alone for auto-fire
    (``past_run_at_left_for_auto_fire``).  A PER-EXECUTION key mints a
    FRESH key for that replay, and a fresh key means a fresh JobItem,
    i.e. a SECOND delivery of the same one-shot.  The slot-stable key
    collapses the replay onto the PRIOR JobItem while that row is still
    LIVE (the substrate's partial UNIQUE index turns the second submit
    into a genuine dedup hit → no second delivery).

    WHY THE KEY ALONE IS NOT ENOUGH (F1(b) owns the terminal case): when
    the prior JobItem is already DONE/DEAD the substrate's terminal/TTL
    fallback re-inserts a FRESH row under a synthetic key suffix and
    returns it carrying the caller's own minted ``job_id`` (the
    "masquerade").  That shape is classified by
    ``instance_messaging.classify_dedup_outcome`` and reconciled by
    ``compensate_dedup_hit`` — the phantom prelude is cancelled and the
    orphan fallback JobItem is cancelled, so the net result is ONE
    delivered chain.  The slot key is what makes the SECOND FIRE
    addressable at all; the compensation is what makes the terminal case
    reconcile.

    THE MASQUERADE ARM'S RECEIPT (accepted, but read it with care): the
    compensation CANCELS the orphan fallback JobItem, so the
    delivery-completed callback closes the receipt keyed by THAT row with
    ``outcome='cancelled'`` — the receipt therefore points at the
    CANCELLED PHANTOM, not at the prior live delivery.  That is
    ACCEPTABLE (the net delivery is ONE, and the receipt is loud about
    the cancellation rather than silent), but it must not be read as
    "the prior fire was cancelled".

    The D3 lateness cap is an OPTIONAL operator backstop (off by
    default) — it is NOT the at-most-once authority.
    """
    return f"scheduler:{source_id}:slot:{run_at_iso}"


def _deferred_idempotency_key(
    source_id: str, run_at_iso: str | None, key_gen: int
) -> str:
    """The deferred delivery's idempotency key (the deferred twin).

    The deferred path is a GENERATION-scoped latch by design (DEC-18):
    the marker-miss fallback re-enqueues under the SAME generation key to
    dedup into the kept delivery, so the key MUST stay stable within a
    generation — it deliberately does NOT carry the fire's execution_id.

    The key is NAMESPACED away from the direct-fire key and the ONE-SHOT
    branch carries its ``run_at`` + generation explicitly
    (``scheduler:{sid}:deferred:{run_at}:v{gen}``). Before the namespace
    existed the one-shot branch returned the bare direct key shape
    ``scheduler:{sid}:{run_at}`` — the SAME string the direct path used,
    so a direct fire and a deferred delivery of one schedule shared one
    latch (a collision killed the second delivery as a "phantom", or —
    post-terminal — masqueraded). The two paths can never collide: the
    direct path is now ``scheduler:{sid}:slot:{run_at}`` and the deferred
    twin is ``scheduler:{sid}:deferred[:{run_at}]:v{gen}``.
    """
    if run_at_iso:
        return f"scheduler:{source_id}:deferred:{run_at_iso}:v{key_gen}"
    return f"scheduler:{source_id}:deferred:v{key_gen}"

#: Outcome vocabulary of ``_coalesce_into`` (the in-place coalescing
#: write): the delivery was rewritten / the guard matched no row (the
#: caller rolls over to a fresh generation) / the scrub failed and the
#: content write was skipped.
_COALESCE_COALESCED = "coalesced"
_COALESCE_ROLLOVER = "rollover"
_COALESCE_SKIPPED = "skipped"
#: The coalesce write's outcome is UNKNOWN (the guarded UPDATE raised — we
#: have NO rowcount proof that the row is gone).  An unknown write outcome
#: is NOT proof of no-row: the pending delivery may still be live, so this
#: token must never be treated as ``_COALESCE_ROLLOVER`` (which authorises
#: a fresh enqueue).  INTERNAL coalesce-path token only — it is mapped to
#: a non-consuming retry outcome, never added to the R8-pinned five-value
#: ``_fire_outcome`` vocabulary.
_COALESCE_WRITE_UNKNOWN = "write_unknown"

#: The age-cap TERMINAL reason token (decisions.md DEC-9's cap block).  The
#: terminal row's ``error_message`` carries this token PLUS the episode key
#: (``since=<iso>``) so the terminal-disposition guard can tell THIS
#: episode's terminal row from an EARLIER episode's (W-A).
_AGE_CAP_REASON_TOKEN = "nondelivery_age_cap"

#: Separator between the age-cap reason token and the episode key it
#: carries (``"nondelivery_age_cap since=2026-10-21T12:00:00+00:00"``).
_AGE_CAP_EPISODE_KEY_SEP = " since="

#: How many recent execution rows the episode-scoped terminal guard scans
#: for a previous terminal disposition.  The guard is about the IMMEDIATE
#: repetition of a disposition (an unrelated row landing between two
#: breaches must not defeat it), not about history.
_AGE_CAP_GUARD_SCAN_LIMIT = 50


def _age_cap_reason(episode_key: str | None) -> str:
    """The age-cap terminal row's reason: the token PLUS the episode key.

    The episode key is the carrier's ``_defer_since`` (the episode's start
    marker — set-if-absent at the FIRST non-delivery outcome).  Carrying it
    in the row is what lets the terminal-disposition guard answer "is THIS
    episode's terminal already on record?" (W-A) instead of "is the LATEST
    row a terminal?" (which both misses a duplicate when an unrelated row
    interleaves and suppresses a LATER episode's legitimate terminal).
    """
    if not episode_key:
        return _AGE_CAP_REASON_TOKEN
    return f"{_AGE_CAP_REASON_TOKEN}{_AGE_CAP_EPISODE_KEY_SEP}{episode_key}"


def _episode_key_from_reason(message: str | None) -> str | None:
    """The episode key a terminal row's reason carries (``None`` if absent).

    A row WITHOUT a key cannot be proven to belong to this episode, so it
    never suppresses a write (the conservative direction: a duplicated row
    is better than a missing terminal record).
    """
    if not message:
        return None
    idx = message.find(_AGE_CAP_EPISODE_KEY_SEP)
    if idx < 0:
        return None
    return message[idx + len(_AGE_CAP_EPISODE_KEY_SEP):].strip() or None


def _scheduler_mint_armed() -> bool:
    """The INERT scheduler-lane mint gate (Proposal B PR1, lane 9).

    STANDING PRODUCT RULING: the scheduler lane stays BARE. The mint is
    armed ONLY when BOTH gates open — the mission-records mode ladder is
    not ``off`` AND the dedicated extension flag
    (``ENSEMBLE_MISSION_RECORDS_SCHEDULER_MINT``) is explicitly set.
    Default configuration → ``False`` → byte-identical pre-PR1 behavior.

    The mint SITE is WIRED — :meth:`SchedulerAdapter._route_via_job_queue`
    calls :func:`daemon.services.mission_record_service.resolve_or_mint_fail_open`
    behind this gate (the scheduler's own durable-enqueue point). The
    gate is what keeps that site inert until the standing ruling flips;
    the cheap extension-flag check runs FIRST so the default path never
    touches the mode ladder.
    """
    if not scheduler_mint_extension_enabled():
        return False
    # The never-raising mode check (``_mode_is_off``) — NOT the raising
    # ``resolve_mission_records_mode()`` resolver: this is a lane-facing
    # path, and a lane must never break on a records-side problem (the
    # module's documented never-raise invariant).
    return not _mode_is_off()


# ── SCHEDULE METRIC CONDITIONS (commission schedule-metric-conditions,
# module sched-metric-gate) ────────────────────────────────────────────────

#: Sentinel prefix of every condition-detail payload (owned by
#: ``daemon.services.schedule_condition.detail_json`` — the JSON always
#: starts with ``{"condition":``). The repository's completion-time
#: preservation and the dispatched-receipt advance both key on THIS exact
#: prefix; do not change it independently of that module.
_CONDITION_DETAIL_SENTINEL = '{"condition":'

#: The extra wall-clock slack (seconds) the gate's ``asyncio.wait_for``
#: adds over the evaluator's own hard timeout. The evaluator enforces its
#: own timeout internally (``schedule_condition.DEFAULT_TIMEOUT_S``); the
#: outer bound exists so a stalled ``asyncio.to_thread`` handoff itself
#: can never stall the tick.
_CONDITION_GATE_SLACK_S = 0.5


def _schedule_condition_module():
    """Import the schedule-condition evaluator lazily.

    The module is owned by a parallel module (merge slot 1) and this
    adapter must stay importable without it — the scheduler's entire
    existing behaviour (and its test suite) lives on this import path, so
    a HARD module-level import would couple the whole adapter to the
    condition module's presence. Every use site wraps this accessor and
    degrades to the loud ``condition_error`` outcome when the import
    fails (fail-closed: an unevaluable condition never fires silently).
    """
    from daemon.services import schedule_condition as _module
    return _module


class SchedulerAdapter(MessageSourceAdapter):
    """Adapter that triggers messages on a schedule.
    
    Supports:
    - Cron expressions (schedule: "0 9 * * 1-5")
    - Interval in seconds (interval_seconds: 300)
    - One-time triggers (run_at: "2025-03-15T10:00:00Z")
    """
    
    # Schedule type constants
    SCHEDULE_TYPE_CRON = "cron"
    SCHEDULE_TYPE_INTERVAL = "interval"
    SCHEDULE_TYPE_ONE_TIME = "one_time"

    # Sentinel return value from ``_get_next_trigger_time`` when a one-shot
    # schedule's ``run_at`` is past-due beyond ``SchedulingConfig.one_shot_max_lateness_seconds``
    # (D3 lateness cap, ADR-003). The ``_run_schedule`` loop branches on
    # this sentinel to call ``_record_skipped_execution`` and NOT dispatch
    # a JobItem. Chosen as a module-level constant (NOT a per-instance
    # singleton) so a plain ``is`` identity check is correct.
    PAST_LATENESS_CAP = "__PAST_LATENESS_CAP__"

    # ------------------------------------------------------------------
    # Fire-outcome vocabulary (decisions.md DEC-9 CRIT-1) — FIVE values.
    # ------------------------------------------------------------------
    # The per-fire outcome gates the ONE-SHOT CONSUMPTION.  The two
    # consuming grounds are DIFFERENT and must never be "unified"
    # (decisions.md DEC-9 CRIT-1 part 4):
    #   * ``deferred_durable`` consumes because a DURABLE delivery exists;
    #   * ``refused_permanent`` consumes because the condition is
    #     PERMANENT (keeping the intent alive would be a 5s spin against a
    #     dead target, not a safety property).
    FIRE_OUTCOME_DIRECT = "direct"
    FIRE_OUTCOME_DEFERRED_DURABLE = "deferred_durable"
    FIRE_OUTCOME_REARMED = "rearmed"
    FIRE_OUTCOME_REFUSED_PERMANENT = "refused_permanent"
    FIRE_OUTCOME_FAILED = "failed"

    #: The outcomes that CONSUME a one-shot.  ``rearmed`` / ``failed``
    #: never consume — the intent survives and the schedule re-arms on the
    #: 5s cadence (decisions.md DEC-9's consumption-gating table).
    _CONSUMING_FIRE_OUTCOMES = frozenset(
        {
            FIRE_OUTCOME_DIRECT,
            FIRE_OUTCOME_DEFERRED_DURABLE,
            FIRE_OUTCOME_REFUSED_PERMANENT,
        }
    )

    #: Terminal Task statuses — a Task in one of these is NOT a live
    #: delivery (the coalescing gate's Task condition is NON-TERMINAL:
    #: a Task flips to RUNNING at claim BEFORE the message_queue row
    #: leaves 'ready' — task/repository.py:2801-2804).
    _TERMINAL_TASK_STATUSES = frozenset(
        {
            TaskStatus.COMPLETED.value,
            TaskStatus.FAILED.value,
            TaskStatus.CANCELLED.value,
            "expired",  # no TaskStatus member — legacy literal, kept
        }
    )

    #: A CLAIMED Task — the delivery is IN FLIGHT and WILL land (C2: the
    #: claim window has BOTH a 'ready' message_queue row AND a running
    #: Task, so the age-cap breach must not abandon it).
    _CLAIMED_TASK_STATUSES = frozenset(
        {TaskStatus.RUNNING.value, TaskStatus.PAUSED.value}
    )

    #: The message_queue statuses that mean "a live delivery exists"
    #: (the W9 guard — ``retrying`` is the live-but-not-yet-claimed case).
    _LIVE_MQ_STATUSES = frozenset(
        {MessageStatus.READY.value, MessageStatus.RETRYING.value}
    )
    
    def __init__(
        self,
        config: SourceConfig,
        on_message: Callable[[IncomingMessage], Awaitable[None]],
        execution_callback: Callable | None = None,
        on_complete_callback: Callable[[str, bool], None] | None = None,
        job_queue_service: "JobQueueService" | None = None,
        source_repo: "SourceRepositoryType" | None = None,
        instance_repo: "SQLModelInstanceRepository" | None = None,
        manager: "InstanceManager | None" = None,
    ):
        """Initialize the scheduler adapter.

        Args:
            config: Source configuration containing schedule parameters
            on_message: Callback for incoming messages
            execution_callback: Optional callback for execution status updates.
                Called with: (execution_id, schedule_id, status, instance_id, error_message)
            on_complete_callback: Optional callback to notify adapter completion.
                Called with: (source_id, completed=True) when one-time schedule finishes.
            job_queue_service: Optional JobQueueService for routing jobs through queue.
                If provided and project_id is configured, jobs will be queued instead of
                immediate execution.
            source_repo: Optional SourceRepository for instance mode run counter tracking.
            instance_repo: Optional InstanceRepository for checking instance status in reuse_instance mode.
            manager: Optional InstanceManager (Phase 5). Required for the
                inline message-Job dispatch path
                (:meth:`_route_via_job_queue`). When None, the inline
                path raises immediately — the legacy TASK-job poll-loop
                path through :meth:`JobQueueService.enqueue` was removed
                in Phase 5; messages must always be JobItems now.
        """
        super().__init__(config, on_message)
        self._execution_callback = execution_callback
        self._on_complete_callback = on_complete_callback  # NEW
        self._manager = manager
        self._job_queue_service = job_queue_service
        self._source_repo = source_repo
        self._instance_repo = instance_repo
        
        # Extract scheduler-specific config
        scheduler_config = config.config
        
        # Instance mode configuration (Task 6)
        instance_mode_str = scheduler_config.get("instance_mode", "new_instance")
        # One-time schedules are forced to new_instance — UNLESS the stored
        # row EXPLICITLY asks for reuse_instance.
        #
        # HISTORY: the force was UNCONDITIONAL. It encoded the "a one-shot
        # is a fresh task, never a continuation" semantics — the exact
        # framing the user ruling of 2026-10-20 (Discord, direct)
        # RETRACTS: a self-alarm must wake the CALLING instance, and the
        # user's own worked example is a ONE-SHOT (arm at 13:00 → fire at
        # 14:00). The stored ``instance_mode`` is the operator's stated
        # intent, so an explicit ``reuse_instance`` is honoured and the
        # engine's existing reuse-instance delivery path (an ordinary user
        # message injected into the mapped instance) does the rest.
        #
        # The DEFAULT is unchanged: a one-time row that says nothing (or
        # says new_instance) still fires into a fresh instance. Measured
        # blast radius at the ruling: 0 live schedule rows carry
        # ``reuse_instance`` — 11 scheduler rows (10 stopped + 1
        # cancelled), all ``new_instance``; the 14 total source_configs
        # also include 3 chat-source rows — so no existing schedule
        # changes behaviour.
        if (
            scheduler_config.get("run_at")
            and instance_mode_str != "reuse_instance"
        ):
            self._instance_mode = SchedulerInstanceMode.NEW_INSTANCE
            logger.debug(f"Force new_instance for one-time schedule: {self.source_id}")
        else:
            self._instance_mode = SchedulerInstanceMode(instance_mode_str)
        
        # Schedule configuration
        self._schedule_type: str | None = None
        self._cron_expression: str | None = None
        self._interval_seconds: int | None = None
        self._run_at: datetime | None = None
        # The CHAIN marker (Central Maintenance System, P1): a config
        # that carries a ``chain`` block describes a SELF-RESCHEDULING
        # one-shot — the adapter rewrites its own ``run_at`` at each
        # consuming fire instead of disabling the row.  The marker is
        # the ONE concept shared by the re-arm seam (here), the boot
        # guard and the archive-aware revive (BR-3) — there is NO
        # hardcoded schedule name anywhere in this file.
        self._chain_config: dict | None = None
        
        # Message configuration
        self._agent: str | None = scheduler_config.get("agent")
        self._message_content: str = scheduler_config.get("message", "")
        
        # Timezone configuration (Phase 1 / Task 2.4 / ADR-002): wire the
        # canonical D2 resolution chain — explicit ``config.timezone`` (when
        # present) wins over ``SchedulingConfig.default_timezone`` over
        # host-local detection over ``datetime.timezone.utc`` (the resolver
        # implements the four-step chain via the ``explicit`` vs ``default``
        # args). Per-config precedence is preserved: an operator who sets
        # ``timezone`` on a schedule row keeps that tz; only schedules
        # WITHOUT an explicit ``timezone`` pick up the daemon-wide default
        # → host-local → UTC chain.
        #
        # NOTE: do NOT default ``scheduler_config.get("timezone", "UTC")``
        # the way the legacy block did — that would inject "UTC" as
        # ``explicit`` and short-circuit step 1 of the resolver chain
        # (ZoneInfo("UTC") resolves cleanly), so the
        # ``SchedulingConfig.default_timezone`` (step 2) and host-local
        # detection (step 3) would never run. ``None`` is the correct
        # sentinel that lets the resolver fall through to step 2 / 3 / 4.
        # The previous default of "UTC" was a legacy safety net that the
        # resolver chain obsoletes.
        timezone_str = scheduler_config.get("timezone")
        try:
            from daemon.config import SchedulingConfig
            _default_tz = SchedulingConfig().default_timezone
        except Exception as cfg_exc:  # noqa: BLE001 — bootstrap-safety
            # Config not yet importable (boot ordering); default to None so
            # the resolver's chain falls through to host-local → UTC.
            logger.debug(
                "SchedulerAdapter.__init__: SchedulingConfig unavailable (%s); "
                "tz chain falls through to host-local detection",
                cfg_exc,
            )
            _default_tz = None
        from daemon.util.tz import resolve_timezone
        self._timezone, _tz_warning = resolve_timezone(
            timezone_str,
            default=_default_tz,
            for_tool=False,
        )
        if _tz_warning:
            # for_tool=False normally returns "" on clean resolution; this
            # branch is reachable only if a future caller switches the
            # adapter to for_tool=True. Logged at WARNING because tz
            # resolution failure is operator-actionable (host tzdb gap or
            # bad ENSEMBLE_SCHEDULING_DEFAULT_TIMEZONE).
            logger.warning(
                f"SchedulerAdapter tz resolution invalid for {self.source_id}: {_tz_warning}"
            )
        
        # Concurrency control
        self._max_concurrent: int = scheduler_config.get("max_concurrent", SCHEDULER_DEFAULT_MAX_CONCURRENT)
        self._running_executions: int = 0
        self._execution_semaphore: asyncio.Semaphore | None = None
        
        # Task queue routing configuration (Tasks 5.1 & 5.3)
        self._project_id: str | None = scheduler_config.get("project_id")
        priority_raw = scheduler_config.get("priority", SCHEDULER_DEFAULT_PRIORITY)
        self._priority: int = self._validate_priority(priority_raw)
        
        if self._project_id:
            logger.info(
                f"SchedulerAdapter queue routing enabled: project_id={self._project_id}, "
                f"priority={self._priority}"
            )
        
        # SCHEDULE METRIC CONDITIONS (commission
        # schedule-metric-conditions, module sched-metric-gate): the gate
        # state is initialized BEFORE ``_parse_schedule_config`` runs —
        # the parse below may populate either field and both must exist
        # by then. ``_condition`` holds a parsed
        # ``schedule_condition.ScheduleCondition``; ``_condition_error``
        # holds the validation code of a MALFORMED condition (the
        # schedule still arms; every tick records ``condition_error``).
        self._condition = None
        self._condition_error: str | None = None

        # Parse and validate schedule configuration
        self._parse_schedule_config(scheduler_config)
        
        # Internal state
        self._scheduler_task: asyncio.Task | None = None
        self._stop_event: asyncio.Event = asyncio.Event()
        self._is_one_time_executed: bool = False
        # D3 lateness cap (ADR-003): stashed by ``_get_next_trigger_time``
        # when it returns the ``PAST_LATENESS_CAP`` sentinel, consumed by
        # the ``_run_schedule`` loop's skip branch.
        self._pending_skip_lateness: float | None = None
        self._pending_skip_cap: int | None = None
        # W1: once-per-run_at skip guard. Tracks the run_at value for
        # which the SKIPPED row was last written so we don't emit a new
        # SKIPPED row on every loop iteration while the operator hasn't
        # updated run_at. Cleared on operator update (when ``_run_at``
        # changes) so a fresh future run_at produces its own SKIPPED
        # audit row.
        self._last_skipped_run_at: datetime | None = None
        # Cron slot anchor (fix/scheduler-cron-slot-anchor): prevents
        # re-derivation of the same cron slot after an early wake.
        # Reset to None on adapter reconstruction (restart / schedule
        # update) — one same-slot re-fire remains possible after a
        # mid-slot restart; accepted.
        self._last_fired_trigger: datetime | None = None
        # The per-fire outcome (decisions.md DEC-9 CRIT-1) — the ONE-SHOT
        # CONSUMPTION gate.  Reset at the start of every fire.
        self._fire_outcome: str = self.FIRE_OUTCOME_DIRECT
        # Set when the RE-ARM branch already took the mandated 5s sleep so
        # the loop does not double-sleep (the re-arm cadence stays 5s).
        self._rearm_cadence_slept: bool = False
        # H3(i) — the IN-MEMORY episode clock.  When the carrier write
        # FAILS the episode is untracked in the DB (the 24h age cap cannot
        # fire on it) — this fallback keeps the cap able to terminate the
        # episode for the adapter's lifetime, so a broken carrier write
        # cannot produce an unbounded 5s re-arm spin.  It is SET-IF-ABSENT
        # (B1): the clock measures the age of the FIRST failed carrier
        # write and ACCUMULATES from there — a plain overwrite would
        # re-stamp it on every re-arm tick, so the visible age would stay
        # below the cap forever and the bound would be ZERO.  It is retired
        # as soon as a carrier write succeeds.
        self._defer_since_in_memory: str | None = None
        
        logger.info(
            f"SchedulerAdapter initialized: type={self._schedule_type}, "
            f"source_id={self.source_id}, timezone={timezone_str}, "
            f"instance_mode={self._instance_mode.value}"
        )
    
    def _validate_priority(self, priority: int) -> int:
        """Validate and clamp priority to valid range.
        
        Args:
            priority: Priority value to validate.
            
        Returns:
            Priority clamped to 1-10 range.
        """
        if not isinstance(priority, int):
            try:
                priority = int(priority)
            except (ValueError, TypeError):
                logger.warning(f"Invalid priority type: {type(priority)}, defaulting to 5")
                return 5
        
        if priority < 1:
            logger.warning(f"Priority {priority} below minimum, clamping to 1")
            return 1
        if priority > 10:
            logger.warning(f"Priority {priority} above maximum, clamping to 10")
            return 10
        
        return priority
    
    def _parse_schedule_config(self, scheduler_config: dict) -> None:
        """Parse and validate schedule configuration.
        
        Args:
            scheduler_config: The configuration dict from SourceConfig
            
        Raises:
            ValueError: If no valid schedule is configured
        """
        # Check for conflicting schedule types
        has_schedule = "schedule" in scheduler_config and scheduler_config["schedule"]
        has_interval = "interval_seconds" in scheduler_config
        has_run_at = "run_at" in scheduler_config and scheduler_config["run_at"]
        
        if has_schedule and has_interval:
            logger.warning(
                f"Both cron and interval specified for {self.source_id}. "
                f"Using cron, ignoring interval_seconds={scheduler_config['interval_seconds']}"
            )
        
        # Check for cron expression
        if has_schedule:
            self._schedule_type = self.SCHEDULE_TYPE_CRON
            self._cron_expression = scheduler_config["schedule"]
            
            # Validate cron expression
            try:
                now = datetime.now(self._timezone)
                cron = croniter(self._cron_expression, now)
                # Try to get next run to validate
                cron.get_next(datetime)
                logger.info(f"Valid cron expression: {self._cron_expression}")
            except CroniterBadCronError as e:
                raise ValueError(f"Invalid cron expression '{self._cron_expression}': {e}")
        
        # Check for interval
        elif "interval_seconds" in scheduler_config:
            interval = scheduler_config["interval_seconds"]
            if not isinstance(interval, int) or interval <= 0:
                raise ValueError(f"interval_seconds must be a positive integer, got: {interval}")
            self._schedule_type = self.SCHEDULE_TYPE_INTERVAL
            self._interval_seconds = interval
            logger.info(f"Interval schedule: every {interval} seconds")
            
        # Check for one-time execution
        elif "run_at" in scheduler_config and scheduler_config["run_at"]:
            run_at_str = scheduler_config["run_at"]
            try:
                # Try parsing ISO format
                self._run_at = datetime.fromisoformat(run_at_str.replace("Z", "+00:00"))
                # If no timezone info, assume UTC
                if self._run_at.tzinfo is None:
                    self._run_at = self._run_at.replace(tzinfo=timezone.utc)
            except ValueError as e:
                raise ValueError(f"Invalid run_at format '{run_at_str}': {e}")
            
            self._schedule_type = self.SCHEDULE_TYPE_ONE_TIME
            logger.info(f"One-time schedule: {self._run_at}")
            
        else:
            raise ValueError(
                "No valid schedule configured. Provide one of: "
                "'schedule' (cron), 'interval_seconds', or 'run_at'"
            )
        
        # SCHEDULE METRIC CONDITIONS (commission
        # schedule-metric-conditions, module sched-metric-gate): parse the
        # optional ``condition`` block. A VALID condition stores a parsed
        # ``ScheduleCondition`` on ``self._condition``; a MALFORMED one is
        # NOT an arming failure — the schedule STILL ARMS and
        # ``self._condition_error`` carries the validation code, so EVERY
        # tick records a ``condition_error`` row (loud, never a silent
        # skip) until the operator fixes the config. An import failure of
        # the evaluator module degrades the same way (fail-closed).
        condition_raw = scheduler_config.get("condition")
        if condition_raw is not None:
            try:
                _sc = _schedule_condition_module()
                self._condition = _sc.parse_condition(condition_raw)
                logger.info(
                    f"Schedule {self.source_id}: metric condition armed "
                    f"(metric={getattr(self._condition, 'metric', '?')})"
                )
            except Exception as exc:  # noqa: BLE001 — the schedule still arms
                # ConditionValidationError (``exc.code``) or an evaluator
                # import failure: both keep the schedule ARMED with a
                # recorded error — every tick then writes a
                # ``condition_error`` row instead of firing unevaluated.
                _code = getattr(exc, "code", None) or type(exc).__name__
                self._condition = None
                self._condition_error = str(_code)
                logger.error(
                    f"Schedule {self.source_id}: metric condition INVALID "
                    f"(code={_code}) — the schedule stays ARMED and every "
                    f"tick records condition_error; fix the config: {exc}"
                )

        # Validate agent and message
        if not self._agent:
            logger.warning("No 'agent' specified in scheduler config")
        if not self._message_content:
            logger.warning("No 'message' specified in scheduler config")

        # The CHAIN marker (Central Maintenance System, P1) — exposed
        # here so the re-arm seam can key on the config's ``chain``
        # block (one concept, one marker) instead of a schedule name.
        # An EMPTY / non-dict ``chain`` is NOT a chain row.
        chain = scheduler_config.get("chain")
        self._chain_config = dict(chain) if isinstance(chain, dict) and chain else None
        if self._chain_config is not None:
            logger.info(
                f"Chain schedule detected for {self.source_id}: "
                f"mode={self._chain_config.get('mode')}"
            )

    async def start(self) -> None:
        """Start the scheduler loop."""
        if self._status == SourceStatus.RUNNING:
            logger.warning(f"Scheduler already running: {self.source_id}")
            return
        
        self._status = SourceStatus.STARTING
        self._error = None
        
        try:
            # Initialize semaphore for concurrency control
            self._execution_semaphore = asyncio.Semaphore(self._max_concurrent)
            
            # Reset stop event
            self._stop_event.clear()
            
            # Start the scheduler loop
            self._scheduler_task = asyncio.create_task(self._run_schedule())
            
            self._status = SourceStatus.RUNNING
            logger.info(f"Scheduler started: {self.source_id}, type={self._schedule_type}")
            
        except Exception as e:
            self._status = SourceStatus.ERROR
            self._error = str(e)
            logger.error(f"Failed to start scheduler: {e}")
            raise
    
    async def stop(self) -> None:
        """Stop the scheduler gracefully."""
        logger.info(f"Stopping scheduler: {self.source_id}")
        
        # Signal stop
        self._stop_event.set()
        
        # Cancel scheduler task
        if self._scheduler_task:
            self._scheduler_task.cancel()
            try:
                await self._scheduler_task
            except asyncio.CancelledError:
                pass
            self._scheduler_task = None
        
        # Wait for running executions to complete (with timeout)
        if self._running_executions > 0:
            logger.info(
                f"Waiting for {self._running_executions} running execution(s) to complete..."
            )
            # Give a grace period for running executions
            try:
                await asyncio.wait_for(
                    self._wait_for_executions(),
                    timeout=SCHEDULER_GRACE_PERIOD_S
                )
            except asyncio.TimeoutError:
                logger.warning(
                    f"Timeout waiting for executions to complete, "
                    f"{self._running_executions} still running"
                )
        
        self._status = SourceStatus.STOPPED
        logger.info(f"Scheduler stopped: {self.source_id}")
    
    async def _wait_for_executions(self) -> None:
        """Wait for all running executions to complete."""
        while self._running_executions > 0:
            await asyncio.sleep(SCHEDULER_DRAIN_CHECK_S)
    
    async def send(self, message: OutgoingMessage) -> bool:
        """Handle responses from scheduled tasks (e.g., child agent outputs).
        
        Since scheduler is a one-way source, responses are logged for monitoring
        rather than sent to an external destination. This method exists to satisfy
        the MessageSourceAdapter interface and handle responses from child sessions
        that inherit the scheduler's root_source.
        
        Args:
            message: Outgoing message containing agent response
            
        Returns:
            True - responses are logged/monitored, always success
        """
        # Log the response for monitoring/debugging scheduled tasks
        content_preview = message.content[:200] + "..." if len(message.content) > 200 else message.content
        logger.info(
            f"Scheduled task response for {message.external_user_id}: {content_preview}"
        )
        
        # Response is logged for monitoring - _store_response was removed (dead code)
        
        return True
    
    async def health_check(self) -> bool:
        """Check if scheduler is healthy.
        
        Returns:
            True if scheduler is running
        """
        if self._status != SourceStatus.RUNNING:
            return False
        
        # Check if scheduler task is still running
        if self._scheduler_task and self._scheduler_task.done():
            # Task completed unexpectedly
            try:
                self._scheduler_task.result()
            except Exception as e:
                self._error = str(e)
                self._status = SourceStatus.ERROR
                return False
        
        return True
    
    async def manual_trigger(self) -> str:
        """Manually trigger the schedule immediately.
        
        Returns:
            execution_id: Unique ID for this manual execution
        """
        if self._status != SourceStatus.RUNNING:
            raise RuntimeError(f"Scheduler not running: {self._status}")
        
        execution_id = str(uuid.uuid4())
        logger.info(f"Manual trigger for {self.source_id}: execution_id={execution_id}")
        
        # Run the trigger asynchronously without waiting
        asyncio.create_task(self._execute_trigger(execution_id))
        
        return execution_id
    
    async def _run_schedule(self) -> None:
        """Main scheduler loop that triggers messages at scheduled times."""
        logger.info(f"Starting scheduler loop: {self.source_id}")

        while not self._stop_event.is_set():
            try:
                # Check if we should trigger now
                next_trigger = self._get_next_trigger_time()

                # D3 lateness cap (ADR-003): if the past-due one-shot is
                # beyond ``one_shot_max_lateness_seconds``, write a SKIPPED
                # schedule_executions row and DO NOT dispatch a JobItem.
                # Schedule remains armed so the operator can re-schedule.
                if next_trigger is self.PAST_LATENESS_CAP:
                    lateness = self._pending_skip_lateness
                    cap = self._pending_skip_cap
                    # Clear pending state so the next iteration (e.g. after
                    # the operator updates run_at) starts fresh.
                    self._pending_skip_lateness = None
                    self._pending_skip_cap = None
                    # W1 once-per-run_at guard: skip the audit row +
                    # callback when this run_at has already produced a
                    # SKIPPED row in this adapter lifetime. The adapter
                    # is reconstructed on schedule update, so a fresh
                    # future run_at produces its own SKIPPED row.
                    if self._last_skipped_run_at == self._run_at:
                        logger.debug(
                            "Skipping repeated SKIPPED for unchanged "
                            f"run_at={self._run_at}; last skip was for "
                            "this same run_at — no new audit row."
                        )
                        await asyncio.sleep(SCHEDULER_ERROR_RETRY_S)
                        continue
                    skip_exec_id = self._record_skipped_execution(
                        lateness=lateness, cap=cap
                    )
                    self._last_skipped_run_at = self._run_at
                    # Notify the execution_callback path with status=SKIPPED
                    # so external observers see the skip event. Reuse the
                    # SAME execution_id the audit row carries so observers
                    # can correlate; on row-write failure ``skip_exec_id``
                    # is ``None`` and we mint a phantom id so the callback
                    # still fires (no skip event would otherwise surface).
                    if skip_exec_id is None:
                        skip_exec_id = f"skipped-phantom-{uuid.uuid4()}"
                    if self._execution_callback:
                        try:
                            self._execution_callback(
                                execution_id=skip_exec_id,
                                schedule_id=self.source_id,
                                status=ExecutionStatus.SKIPPED.value,
                                instance_id=None,
                                error_message=(
                                    f"past_lateness_cap: lateness={lateness}s, cap={cap}s"
                                ),
                            )
                        except Exception as cb_exc:
                            logger.warning(f"Execution callback error (skip): {cb_exc}")
                    # Brief pause to avoid a tight loop if the cap is hit
                    # repeatedly with the same run_at (operator hasn't
                    # updated). Matches the existing SCHEDULER_ERROR_RETRY_S
                    # retry-loop convention.
                    await asyncio.sleep(SCHEDULER_ERROR_RETRY_S)
                    continue

                if next_trigger is None:
                    # One-time trigger already executed
                    if self._schedule_type == self.SCHEDULE_TYPE_ONE_TIME:
                        logger.info(f"One-time schedule completed: {self.source_id}")
                        break
                    logger.error(f"Could not determine next trigger time: {self.source_id}")
                    break

                # Calculate wait time
                now = datetime.now(self._timezone)
                if next_trigger.tzinfo is None:
                    next_trigger = next_trigger.replace(tzinfo=self._timezone)

                wait_seconds = (next_trigger - now).total_seconds()

                if wait_seconds > 0:
                    # Wait until next trigger time
                    logger.debug(
                        f"Next trigger for {self.source_id} in {wait_seconds:.1f}s "
                        f"(at {next_trigger.isoformat()})"
                    )

                    # Use wait_for with stop event to allow graceful shutdown
                    try:
                        await asyncio.wait_for(
                            self._stop_event.wait(),
                            timeout=wait_seconds
                        )
                        # Stop event was set, exit gracefully
                        if self._stop_event.is_set():
                            break
                    except asyncio.TimeoutError:
                        # Timeout means we reached the trigger time
                        pass

                # Cron slot anchor: record the slot we are about to fire
                # BEFORE emitting, so an early wake on the next loop iteration
                # cannot re-derive this same slot.  (Recurring fires emit no
                # idempotency key by design — see module docstring.)
                self._last_fired_trigger = next_trigger

                # Trigger the scheduled message
                await self._emit_scheduled_message()

                # For one-time schedules, exit after execution
                if self._schedule_type == self.SCHEDULE_TYPE_ONE_TIME:
                    # CONSUMPTION GATE (R8 / DEC-9 CRIT-1): a one-shot is
                    # consumed ONLY on a durable outcome.  ``direct`` /
                    # ``deferred_durable`` / ``refused_permanent`` consume;
                    # ``rearmed`` / ``failed`` NEVER do — the intent
                    # survives and the schedule re-arms on the 5s cadence.
                    if self._fire_outcome in self._CONSUMING_FIRE_OUTCOMES:
                        if await self._handle_consumed_one_time():
                            # The CHAIN row was re-armed: the next trigger
                            # is the freshly minted next-week instant, so
                            # the loop stays alive (the chain is
                            # self-rescheduling).
                            continue
                        break
                    # NOT consumed — re-arm on the mandated cadence (the
                    # branch that already took the sleep does not sleep
                    # twice).
                    logger.warning(
                        "Scheduler %s: the one-time fire was NOT consumed "
                        "(outcome=%s) — the schedule re-arms",
                        self.source_id,
                        self._fire_outcome,
                    )
                    if not self._rearm_cadence_slept:
                        await asyncio.sleep(SCHEDULER_ERROR_RETRY_S)
                    continue

            except asyncio.CancelledError:
                # Scheduler was cancelled
                break
            except Exception as e:
                logger.error(f"Scheduler error for {self.source_id}: {e}", exc_info=True)
                # Brief pause before retry to avoid tight loop on errors
                await asyncio.sleep(SCHEDULER_ERROR_RETRY_S)

        logger.info(f"Scheduler loop ended: {self.source_id}")

    async def _handle_consumed_one_time(self) -> bool:
        """Handle a CONSUMING one-shot outcome (the re-arm authority).

        Returns:
            ``True`` when the row was RE-ARMED (a chain row) — the
            caller MUST then CONTINUE the loop, because the next
            trigger is the freshly minted next-week instant.
            ``False`` when the one-shot is FINISHED — the caller breaks
            the loop.

        A CHAIN row (a config that carries a ``chain`` block) is the
        self-rescheduling weekly trigger of the Central Maintenance
        System: the completion callback that DISABLES a one-shot
        (``daemon/sources/registry.py:608-620``) is SKIPPED for it and
        the row's ``run_at`` is rewritten to the next week's instant
        instead.  The rewrite is a READ-MODIFY-WRITE of the COMPLETE
        config — ``update_source_config`` FULL-REPLACES the config
        column (``daemon/repositories/source/repository.py:178-201``),
        so every other key (agent / message / timezone / recurrence /
        instance_mode / project_id / chain) is carried over verbatim.

        THIS IS NOT the 5s same-episode re-arm (R-P1-2): the ``rearmed``
        fire outcome (a deferred delivery that re-armed inside the same
        episode) is NOT a consuming outcome, so it never reaches this
        method — the one-shot is not consumed and the loop takes the 5s
        cadence branch instead.
        """
        if self._chain_config is not None:
            status = await self._rearm_chain_row()
            if status == "rearmed":
                # The next trigger is the new instant — the chain lives.
                self._is_one_time_executed = False
                return True
            # Not re-armed.  The one-shot IS consumed here (the executed
            # flag is NOT reset: a reset with a stale ``run_at`` would
            # spin the 5s cadence instead of waiting for the next slot).
            self._is_one_time_executed = True
            if status == "skipped_operator":
                logger.info(
                    "Scheduler %s: the chain row is cancelled/paused — the "
                    "operator's intent wins; the chain stays halted",
                    self.source_id,
                )
            else:
                logger.error(
                    "Scheduler %s: the chain row could NOT be re-armed — the "
                    "row stays armed and the boot guard retries at the next "
                    "boot",
                    self.source_id,
                )
            return False

        self._is_one_time_executed = True
        logger.info(f"One-time schedule executed: {self.source_id}")
        # NEW: Notify completion so adapter can disable itself
        if self._on_complete_callback:
            try:
                self._on_complete_callback(self.source_id, completed=True)
            except Exception as e:
                logger.warning(f"on_complete_callback failed: {e}")
        return False

    async def _rearm_chain_row(self) -> str:
        """Rewrite the chain row's ``run_at`` for the next week.

        The write is a READ-MODIFY-WRITE of the COMPLETE config (the
        config column is full-replaced).  Because the idempotency key
        is the SLOT key derived from ``self._run_at``
        (``scheduler:{source_id}:slot:{run_at.isoformat()}``), the new
        week mints a NEW key automatically — the re-arm moves the fire
        to a DIFFERENT slot, so it is a new delivery and not a
        duplicate of the slot that just fired.

        The next slot is the next weekday-D occurrence counted from the
        re-arm (``allow_today=False``) — the re-arm must never land on
        the same day it just fired, and the effective interval is
        therefore 5–13 days rather than exactly 7 (BR-1 sub-semantics).

        Returns:
            ``"rearmed"`` — the row now carries the next week's instant;
            ``"skipped_operator"`` — the row is cancelled or paused (the
            operator's intent wins; NOTHING is written);
            ``"failed"`` — the re-arm could not be performed (invalid
            knobs, an unreadable row, or a failed persistence write).
            The row is left ARMED in that case so the boot guard (or the
            adapter's past-due auto-fire) can deliver the run later.
        """
        if self._source_repo is None:
            logger.error(
                "Scheduler %s: cannot re-arm the chain row — no source repo",
                self.source_id,
            )
            return "failed"
        try:
            live = self._source_repo.get_source_config(self.source_id)
        except Exception as exc:  # noqa: BLE001 — the re-arm never raises
            logger.error(
                "Scheduler %s: cannot read the chain row for the re-arm: %s",
                self.source_id,
                exc,
            )
            return "failed"
        if live is None:
            logger.error(
                "Scheduler %s: cannot re-arm the chain row — the row is gone",
                self.source_id,
            )
            return "failed"

        status = str(getattr(live, "status", "") or "").strip().lower()
        if status == SourceStatus.CANCELLED.value:
            return "skipped_operator"
        if not getattr(live, "enabled", True):
            return "skipped_operator"

        config = dict(getattr(live, "config", None) or {})
        try:
            from daemon.services.maintenance_schedule_knobs import (
                pick_next_fire_instant,
                read_maintenance_knobs,
            )

            knobs = read_maintenance_knobs()
            picked = pick_next_fire_instant(
                knobs,
                now=datetime.now(timezone.utc),
                allow_today=False,
            )
        except Exception as exc:  # noqa: BLE001 — the knobs are fail-closed
            logger.error(
                "Scheduler %s: the maintenance knobs are invalid — no re-arm "
                "(fail-closed): %s",
                self.source_id,
                exc,
            )
            return "failed"

        # The chain-key refresh is the SEEDER's (BR-3 — one concept, one
        # marker): the seeder force-sets the chain marker, so the adapter
        # can never re-introduce a divergent mode literal of its own.
        new_config = refresh_chain_keys(config, picked=picked, knobs=knobs)

        try:
            updated = self._source_repo.update_source_config(
                self.source_id,
                config=new_config,
                enabled=True,
            )
        except Exception as exc:  # noqa: BLE001 — the re-arm never raises
            logger.error(
                "Scheduler %s: the chain re-arm write failed: %s",
                self.source_id,
                exc,
            )
            return "failed"
        if updated is None:
            logger.error(
                "Scheduler %s: the chain re-arm write found no row",
                self.source_id,
            )
            return "failed"

        # The completion callback is SKIPPED for chain rows, so the status
        # is explicitly promoted to RUNNING here (a stopped/cancelled row
        # is skipped by the registry's boot filter).
        try:
            self._source_repo.update_source_status(
                self.source_id, SourceStatus.RUNNING.value
            )
        except Exception as exc:  # noqa: BLE001 — the status is best-effort
            logger.warning(
                "Scheduler %s: could not promote the chain row to running: %s",
                self.source_id,
                exc,
            )

        # The in-memory state follows the persisted one: the next trigger
        # is the new instant, and the idempotency key (derived from
        # ``self._run_at``) is therefore a NEW key for the new week.
        self._run_at = picked.instant_utc
        self._last_skipped_run_at = None
        logger.info(
            "Scheduler %s: chain re-armed for %s (local %s %s)",
            self.source_id,
            picked.run_at_iso,
            picked.local_time,
            knobs.timezone,
        )
        return "rearmed"

    def _get_next_trigger_time(self):
        """Calculate next trigger time based on schedule type.

        Returns:
            - ``datetime`` of next trigger (for cron / interval / valid one-shot)
            - ``None`` if no more triggers (one-shot already executed, or
              cron / interval has no future time)
            - ``PAST_LATENESS_CAP`` sentinel (one-shot past-due beyond
              ``SchedulingConfig.one_shot_max_lateness_seconds``) — the
              ``_run_schedule`` loop branches on this to write a SKIPPED
              ``schedule_executions`` row and NOT dispatch a JobItem.
        """
        now = datetime.now(self._timezone)

        if self._schedule_type == self.SCHEDULE_TYPE_CRON:
            if not self._cron_expression:
                return None
            # Cron slot anchor: an early wake (monotonic clock ahead of the
            # wall clock) re-derives the next fire from a `now` that is still
            # before the nominal slot, yielding the SAME slot and a duplicate
            # fire.  Advance `now` past the last fired trigger so the next
            # cron occurrence is computed strictly after it.  Normal timing
            # (now > last_fired) leaves `now` untouched.
            if self._last_fired_trigger is not None and now <= self._last_fired_trigger:
                now = self._last_fired_trigger + timedelta(microseconds=1)
            # F2 / D8 (DST fix, 2026-10-02): croniter 6.0.0 has a defect
            # family on the recurring-cron path that emits phantom
            # fires (or silently drops real fires) around DST
            # transitions. ``daemon.util.tz.compute_next_cron_fire``
            # wraps croniter with re-anchoring + roundtrip phantom
            # detection + cron-expression-literal recovery; the
            # canonical DST rule (architecture §4.2 / ADR-008) lives
            # in ``daemon.util.tz.anchor_local_to_utc`` and is shared
            # by one-shot + cron paths. See the helper's docstring
            # for the empirical croniter-6.0.0 trace.
            try:
                from daemon.util.tz import compute_next_cron_fire as _next_cron_fire
                cron_fire = _next_cron_fire(
                    self._cron_expression, now, self._timezone,
                )
                if cron_fire is not None:
                    return cron_fire
            except Exception as cron_exc:  # noqa: BLE001 — fallback
                # Fall back to direct croniter on any unexpected
                # failure (e.g. tz helper import error, downstream
                # regression). Croniter's broken DST behavior is the
                # known-bad shape — we'd rather emit a degraded fire
                # than no fire at all (legacy behavior).
                logger.warning(
                    "scheduler._get_next_trigger_time: cron-path DST "
                    "fix failed (expr=%r, tz=%s): %s; falling back "
                    "to direct croniter",
                    self._cron_expression, self._timezone, cron_exc,
                )
            try:
                cron = croniter(self._cron_expression, now)
                return cron.get_next(datetime)
            except CroniterBadCronError as e:
                logger.error(f"Cron parsing error: {e}")
                return None

        elif self._schedule_type == self.SCHEDULE_TYPE_INTERVAL:
            if not self._interval_seconds:
                return None
            # For interval, next trigger is now + interval
            return now + timedelta(seconds=self._interval_seconds)

        elif self._schedule_type == self.SCHEDULE_TYPE_ONE_TIME:
            if self._is_one_time_executed:
                return None
            # If run_at is in the past, trigger now.
            #
            # ``run_at`` is parsed once in ``_parse_schedule_config`` where
            # naive ISO inputs are anchored to ``self._timezone`` (or
            # assumed-UTC if tzinfo is None and timezone is ``UTC``).
            # After that point, ``run_at`` is ALWAYS tz-aware when
            # ``__init__`` was the construction path (the only production
            # path — adapter is constructed via
            # ``SourceRegistry._create_adapter_from_config``); no
            # ``as tz-aware`` re-anchor is reachable here. The helper
            # ``daemon.util.tz.anchor_local_to_utc`` (architecture §4.2)
            # is the canonical anchor for any NEW one-shot surface
            # (phase-2 tools/REST/service).
            run_at = self._run_at

            if run_at <= now:
                # Past-due. Check the D3 lateness cap (ADR-003) before
                # firing. Cap is opt-in via SchedulingConfig; ``None`` means
                # unlimited (legacy behavior preserved).
                try:
                    from daemon.config import SchedulingConfig
                    cap = SchedulingConfig().one_shot_max_lateness_seconds
                except Exception as cfg_exc:  # noqa: BLE001 — bootstrap-safety
                    logger.debug(
                        "scheduler: SchedulingConfig unavailable (%s); "
                        "treating cap as None (unlimited)",
                        cfg_exc,
                    )
                    cap = None
                if cap is not None:
                    lateness = (now - run_at).total_seconds()
                    if lateness > cap:
                        # Beyond cap — write a SKIPPED row, do NOT dispatch.
                        # Signal the loop via the PAST_LATENESS_CAP sentinel.
                        logger.info(
                            f"Scheduler {self.source_id}: past-due one-shot "
                            f"lateness={lateness:.0f}s exceeds cap={cap}s; "
                            f"recording SKIPPED, no dispatch"
                        )
                        # Stash the lateness/cap values for the loop to pick
                        # up via ``_pending_skip_*`` (no return-value tuple
                        # because the signature must stay compatible with
                        # callers that use ``is None`` / ``is PAST_LATENESS_CAP``
                        # identity checks).
                        self._pending_skip_lateness = lateness
                        self._pending_skip_cap = cap
                        return self.PAST_LATENESS_CAP
                return now  # Trigger now (legacy behavior preserved when cap is None)

            return run_at

        return None
    
    def _record_skipped_execution(self, *, lateness: float | None, cap: int | None) -> str | None:
        """Write a SKIPPED ``schedule_executions`` row for a past-lateness-cap one-shot (D3).

        ADR-003 — schedule remains armed (NOT disabled); operator can update
        ``run_at`` to a future time and re-fire. The execution_id prefix
        ``skipped-`` distinguishes cap-skips from real runs in list output.

        Uses the 2-call pattern (correction (a), architecture §8):
        ``record_execution_start(...)`` THEN ``record_execution_complete(...)``.
        ``record_execution_complete`` does NOT accept a ``schedule_id`` kwarg
        — verified by grep against ``daemon/repositories/source/repository.py:570``.
        We do NOT invent one (would diverge from the substrate).

        Synchronous helper — called from the async ``_run_schedule`` loop; the
        ``source_repo`` is the SQLModelSourceRepository (SQLite/Postgres) and
        both methods open their own sessions internally, so this is safe
        to call from the async loop (it blocks the loop briefly; mirrors the
        existing fire-and-forget ``execution_callback`` pattern at
        ``registry.py:490-496``).

        Returns the ``execution_id`` written to the row (or ``None`` when
        no row was written). Callers use this to echo the SAME id into
        ``_execution_callback`` so observers can correlate the SKIPPED
        event with the audit row (previously a separate ``uuid.uuid4()``
        was minted for the callback, leaving observers looking at a
        phantom id that never appears in the row).
        """
        if self._source_repo is None:
            logger.warning(
                f"Scheduler {self.source_id}: cannot record SKIPPED execution "
                f"(no source_repo); cap_skipped_row missing for lateness={lateness}s"
            )
            return None

        execution_id = f"skipped-{uuid.uuid4()}"
        error_message = f"past_lateness_cap: lateness={lateness}s, cap={cap}s"
        try:
            # Call 1: open the row in TRIGGERED state (status default for record_execution_start).
            self._source_repo.record_execution_start(
                schedule_id=self.source_id,
                instance_id=None,
                execution_id=execution_id,
            )
            # Call 2: immediately transition to SKIPPED with the error message.
            self._source_repo.record_execution_complete(
                execution_id=execution_id,
                status=ExecutionStatus.SKIPPED.value,
                error_message=error_message,
            )
            logger.info(
                f"Scheduler {self.source_id}: recorded SKIPPED execution "
                f"{execution_id[:16]}... ({error_message})"
            )
            return execution_id
        except Exception as exc:
            # Logging-only — a failed audit row is preferable to silently
            # dispatching the JobItem the cap was meant to suppress.
            logger.error(
                f"Scheduler {self.source_id}: failed to record SKIPPED "
                f"execution (lateness={lateness}s, cap={cap}s): {exc}",
                exc_info=True,
            )
            return None

    def _format_continuation_message(self, original_message: str, run_number: int) -> str:
        """Format a continuation message with #N prefix for reuse_instance mode.
        
        Args:
            original_message: The original scheduled message content.
            run_number: The current run number for this session.
            
        Returns:
            Formatted message with continuation prefix and instructions.
        """
        continuation_template = f"""#{run_number}

[CONTINUATION - Run #{run_number}]

This is scheduled execution #{run_number} of a multi-run session.
The previous runs have been completed. Continue the work incrementally:

1. Review the context and progress from prior runs (if any)
2. Build upon previous work, do not repeat what was already done
3. Focus on advancing the task rather than restarting from scratch
4. Provide incremental progress reports

Original scheduled task:
{original_message}
"""
        return continuation_template
    
    def _is_instance_active(self) -> tuple[bool, str | None, str | None]:
        """Check if the mapped instance is currently active (running or waiting).
        
        For reuse_instance mode, checks if the mapped instance exists and is active.
        If the instance is running or waiting, execution should be skipped.
        
        Returns:
            Tuple of (is_active, instance_id, instance_status).
            - is_active: True if instance exists and status is running/waiting.
            - instance_id: The instance ID if mapping exists, None otherwise.
            - instance_status: The instance status string if mapping exists, None otherwise.
        """
        # Only applicable for reuse_instance mode
        if self._instance_mode != SchedulerInstanceMode.REUSE_INSTANCE:
            return False, None, None
        
        # Check if we have the required dependencies
        if not self._source_repo or not self._instance_repo:
            logger.debug(
                f"Cannot check instance status: source_repo={self._source_repo is not None}, "
                f"instance_repo={self._instance_repo is not None}"
            )
            return False, None, None
        
        # Get instance mapping (source_id is used as external_user_id for scheduler)
        try:
            mapping = self._source_repo.get_instance_mapping(
                self.source_id, 
                self.source_id
            )
        except Exception as e:
            logger.warning(f"Failed to get instance mapping: {e}")
            return False, None, None
        
        if not mapping:
            logger.debug(f"No instance mapping found for {self.source_id}")
            return False, None, None
        
        # Get instance status
        try:
            instance = self._instance_repo.get(mapping.agent_instance_id)
        except Exception as e:
            logger.warning(f"Failed to get instance: {e}")
            return False, None, None
        
        if not instance:
            logger.debug(f"Instance not found: {mapping.agent_instance_id}")
            return False, None, None
        
        # Check if instance is active (running or waiting)
        # Note: instance.status is a string, compare with enum values
        is_active = instance.status in (
            InstanceStatus.RUNNING.value,
            InstanceStatus.WAITING.value,
            InstanceStatus.WAITING_CHILDREN.value,
        )
        
        return is_active, mapping.agent_instance_id, instance.status

    def _instance_is_superseded(self, instance_id: str | None) -> bool:
        """B28/B41 — TRUE iff the instance carries a supersession record.

        A read error (or an absent engine) FAILS OPEN: the G1 enqueue gate
        is the authoritative fence, so a fail-open here is only a missed
        optimisation, never an un-fenced turn. A fenced target is NOT
        reusable and must never receive a scheduled fire (the crash window
        can leave the row RUNNING).
        """
        from daemon.services.supersession import predecessor_is_fenced

        return predecessor_is_fenced(
            instance_id, engine=getattr(self._instance_repo, "engine", None)
        )

    # ------------------------------------------------------------------
    # Scheduler deferred delivery (commission
    # ``scheduler-deferred-alarm-delivery``).
    #
    # The DEFECT this fixes: a scheduled fire at a BUSY caller was
    # SILENTLY DROPPED (no JobItem / Task / MessageQueue row / audit row)
    # and a one-shot was still CONSUMED — the alarm was permanently lost
    # with zero trace (plan §(a)).
    #
    # The fix: the fire becomes a DURABLE PENDING delivery to the PINNED
    # caller (a PENDING Task + a MessageQueue row + a JobItem), the fire is
    # recorded in ``schedule_executions`` as ``deferred``, and repeated
    # fires COALESCE into that ONE pending delivery (never a second live
    # delivery — at-most-once is the invariant this commission restores).
    # ------------------------------------------------------------------

    def _defer_bounds(self) -> tuple[int, int]:
        """``(count_cap, max_age_seconds)`` from ``SchedulingConfig``.

        The two bounds are pydantic-settings knobs, NOT DDL (decisions.md
        DEC-19) — the migration delta stays EMPTY.
        """
        try:
            from daemon.config import SchedulingConfig

            cfg = SchedulingConfig()
            return int(cfg.defer_max_count), int(cfg.defer_max_age_seconds)
        except Exception as cfg_exc:  # noqa: BLE001 — bootstrap-safety
            logger.debug(
                "Scheduler %s: SchedulingConfig unavailable (%s); using the "
                "documented deferral defaults",
                self.source_id,
                cfg_exc,
            )
            return 16, 86400

    def _defer_state(self) -> dict[str, Any]:
        """The episode carrier, read from the schedule row's ``config`` JSON.

        Keys (plan §(c) C0 / decisions.md DEC-12): ``_defer_gen`` ·
        ``_defer_message_id`` · ``_defer_count`` · ``_defer_since``.
        """
        if self._source_repo is None:
            return {}
        try:
            row = self._source_repo.get_source_config(self.source_id)
        except Exception as exc:  # noqa: BLE001 — a read failure is not fatal
            logger.warning(
                "Scheduler %s: defer-state read failed: %s", self.source_id, exc
            )
            return {}
        if row is None:
            return {}
        return dict(getattr(row, "config", None) or {})

    async def _apply_defer_state(self, **kwargs: Any) -> bool:
        """Atomic carrier write — NEVER a Python read-modify-write.

        ``update_source_config`` replaces the whole ``config`` dict (its
        docstring forbids per-key mutation), so every per-key carrier
        mutation goes through ``apply_scheduler_defer_state`` (the
        dialect-aware ``jsonb_set`` / ``json_set`` + ``RETURNING`` pattern).

        FAMILY CLOSURE (H3): this is the FIFTH member of the
        ``_record_execution_start`` family — the carrier write is no
        longer swallowed.  It returns success/failure and EVERY call site
        gates it (a failed carrier write means the episode is UNTRACKED —
        the 24h age cap cannot fire on it — so the caller must be loud).

        F-N1: the repository's return value is HONOURED.  A missing source
        row makes ``apply_scheduler_defer_state`` return ``None`` (a warn,
        no raise) — the write did NOT happen, so a ``None`` result is a
        FAILED write.  Reporting it as a success retired the in-memory
        episode clock while the carrier stayed untracked, and the age cap
        could never fire on that path (the same false-success class this
        commission closed everywhere else).

        Returns:
            ``True`` when the carrier was written, ``False`` on a write
            failure (the token ``carrier_write_failed`` is logged).
        """
        if self._source_repo is None:
            logger.error(
                "Scheduler %s: carrier_write_failed — the carrier write was "
                "SKIPPED (%s, no source_repo); the episode is UNTRACKED",
                self.source_id,
                sorted(kwargs),
            )
            return False
        try:
            result = await asyncio.to_thread(
                self._source_repo.apply_scheduler_defer_state, self.source_id, **kwargs
            )
        except Exception as exc:  # noqa: BLE001 — the failure is surfaced, not swallowed
            logger.error(
                "Scheduler %s: carrier_write_failed — the carrier write FAILED "
                "(%s): %s; the episode is UNTRACKED (the 24h age cap cannot "
                "fire on it)",
                self.source_id,
                sorted(kwargs),
                exc,
            )
            return False
        if result is None:
            # F-N1: the repository found NO source row (it warns and
            # returns None) — the write did NOT happen.  A missing row is
            # a FAILED write, never a silent success.
            logger.error(
                "Scheduler %s: carrier_write_failed — the carrier write found "
                "NO source row (%s); the episode is UNTRACKED (the 24h age "
                "cap cannot fire on it)",
                self.source_id,
                sorted(kwargs),
            )
            return False
        return True

    def _queue_repository(self) -> Any:
        """The message-queue repository (the coalescing write target)."""
        return getattr(self._manager, "_queue_repository", None)

    def _task_repository(self) -> Any:
        """The task repository (the per-delivery durable-evidence check)."""
        return getattr(self._manager, "_task_repo", None)

    def _scrub_body(self, body: str, actor: str) -> str | None:
        """Re-scrub a body before it is (re)written to the queue.

        The scrub seam is a FUNCTION, not a location (architect §3,
        ADR-1): the coalescing in-place update calls the very same helper
        ``instance_messaging`` uses before the INSERT.

        FAIL CLOSED on a scrub failure: ``None`` is returned and the caller
        MUST NOT write the body at all.  Writing the RAW (unscrubbed) body
        would breach the house scrub doctrine (the persisted queue-row body
        is a scrub seam) — so the write is SKIPPED entirely instead.
        """
        try:
            from daemon.services.secret_persistence_scrub import scrub_enqueued_body

            return scrub_enqueued_body(body, actor=actor)
        except Exception as exc:  # noqa: BLE001 — the body is NOT written raw
            logger.error(
                "Scheduler %s: enqueue-body scrub failed — the body write is "
                "SKIPPED (the raw body is never persisted): %s",
                self.source_id,
                exc,
            )
            return None

    def _format_deferred_message(
        self, count: int, cap: int, instance_status: str | None, run_number: int
    ) -> str:
        """The deferred body — carries the LIVE missed-occurrence count.

        The saturation display is ``'<cap>+'`` when the count is pinned at
        the cap (NOT ``min(count+1, cap)``, which would write '16' —
        decisions.md DEC-19 / plan §(e) pin #3's Blocking-4 leg).
        """
        display = f"{cap}+" if count >= cap else str(count)
        plural = "occurrence" if count == 1 else "occurrences"
        status = instance_status or "busy"
        continuation = self._format_continuation_message(
            self._message_content, run_number
        )
        return (
            f"{continuation}\n"
            f"[DEFERRED — {display} {plural} coalesced]\n"
            f"The scheduled alarm could not be delivered at the fire instant: "
            f"the target instance was {status}. It is queued as the target's "
            f"NEXT turn and carries the live count of missed occurrences "
            f"({display})."
        )

    def _deferred_metadata(
        self, deferred_execution_id: str, count: int, instance_status: str | None
    ) -> dict[str, Any]:
        """The metadata a deferred delivery carries.

        W4 (decisions.md DEC-12): the metadata carries the SUBSTITUTED
        ``deferred-`` execution id — the id of the DEFERRED row this
        commission writes — and NEVER the busy fire's own ``execution_id``
        (that id belongs to a row that was never INSERTed).
        """
        return {
            "scheduler": {
                "execution_id": deferred_execution_id,
                "trigger_type": "scheduled",
                "trigger_time": datetime.now(self._timezone).isoformat(),
                "instance_mode": self._instance_mode.value,
                "deferred": True,
                "deferred_count": count,
                "target_status": instance_status,
            },
            "agent": self._agent,
            "force_new_instance": False,
            "deferred_execution_id": deferred_execution_id,
        }

    def _deferred_idempotency_key(self, key_gen: int) -> str:
        """The idempotency key of a deferred delivery.

        Delegates to the module function (F1(a): the one-shot branch is
        namespaced + generation-scoped — see its docstring). The key is
        the dedup latch ONLY — the authoritative coalescing state is the
        forward-carried ``_defer_message_id`` (never a key lookup).
        """
        run_at_iso = (
            self._run_at.isoformat()
            if (
                self._schedule_type == self.SCHEDULE_TYPE_ONE_TIME
                and self._run_at is not None
            )
            else None
        )
        return _deferred_idempotency_key(self.source_id, run_at_iso, key_gen)

    def _task_for_message(self, message_id: str) -> Any:
        """The Task row for a delivery id — the PER-DELIVERY predicate.

        Blocking 1 (decisions.md DEC-9): the predicate is per-DELIVERY —
        the Task's ``message_id`` must EQUAL the delivery's id.  A
        per-INSTANCE form would be satisfied by a DECOY task (a busy
        caller routinely holds unrelated PENDING tasks).

        RAISE-vs-ABSENT (W3): a lookup EXCEPTION is NOT the same as "no
        Task".  The exception returns the ``_TASK_LOOKUP_FAILED`` sentinel
        so the caller can tell "the Task is absent" (a real answer) from
        "the DB did not answer" (an unknown) — at a partial-DB-failure
        breach tick an unknown must NOT be read as "nothing is in flight"
        (that would write a FALSE failed row for a possibly-live
        delivery).
        """
        task_repo = self._task_repository()
        if task_repo is None:
            return None
        try:
            return task_repo.get_by_message(message_id)
        except Exception as exc:  # noqa: BLE001 — a read failure is not "absent"
            logger.warning(
                "Scheduler %s: task lookup failed for %s: %s",
                self.source_id,
                message_id,
                exc,
            )
            return _TASK_LOOKUP_FAILED

    def _delivery_task_is_live(self, message_id: str) -> bool | object:
        """Is the delivery named by ``message_id`` still live?

        The conjunction, explicitly: live ⇔ the Task is NON-terminal AND
        the message_queue row status is 'ready'/'retrying'; the
        terminal-Task test short-circuits first (a terminal Task returns
        False before the MQ row is consulted).

        [LEADER-RULED — iter-003 B3] The coalescing LIVENESS test is the
        MQ status guard (``status IN ('ready','retrying')`` — W9); the
        Task condition is the STRANDED-DELIVERY test and it is
        **NON-TERMINAL** here (a Task flips to RUNNING at claim —
        ``task/repository.py:2801-2804`` — BEFORE the message_queue row
        leaves 'ready', so a PENDING-only gate would fail inside that
        code-verified window and open a SECOND live delivery).

        TRI-STATE (H2): a read that RAISES is UNKNOWN, never a confident
        negative.  ``False`` means "definitively not live"; the
        ``_LIVENESS_UNKNOWN`` sentinel means "the DB did not answer" —
        the caller must NOT open a fresh generation on an unknown (the
        pending delivery may still be live).
        """
        task = self._task_for_message(message_id)
        if task is _TASK_LOOKUP_FAILED:
            # The Task read did not answer -> UNKNOWN (not "not live").
            return _LIVENESS_UNKNOWN
        if task is None:
            return False
        status = getattr(task, "status", None)
        if status in self._TERMINAL_TASK_STATUSES:
            return False
        mq_repo = self._queue_repository()
        if mq_repo is None:
            return False
        try:
            row = mq_repo.get(message_id)
        except Exception as exc:  # noqa: BLE001 — UNKNOWN, not a confident negative
            logger.error(
                "Scheduler %s: liveness_read_unknown — the liveness read for "
                "%s FAILED (%s); the delivery's liveness is UNKNOWN (it is "
                "NOT treated as 'not live')",
                self.source_id,
                message_id,
                exc,
            )
            return _LIVENESS_UNKNOWN
        if row is None:
            return False
        return getattr(row, "status", None) in self._LIVE_MQ_STATUSES

    def _record_execution_start(self, execution_id: str, instance_id: str | None) -> bool:
        """Open the audit row (the 2-call start->complete pattern).

        Returns ``True`` when the row was written.

        FAIL CLOSED (L-1 / architect §15.8): the audit-row write failure
        must NOT be treated as "the audit trail is fine".  On the dispatch
        leg (the deferred enqueue) a write failure means the dispatch does
        NOT happen at all — the caller checks this return value and
        refuses to enqueue.
        """
        if self._source_repo is None:
            logger.error(
                "Scheduler %s: cannot open the execution row %s (no "
                "source_repo) — the audit write FAILED",
                self.source_id,
                execution_id,
            )
            return False
        try:
            self._source_repo.record_execution_start(
                schedule_id=self.source_id,
                instance_id=instance_id,
                execution_id=execution_id,
            )
            return True
        except Exception as exc:  # noqa: BLE001 — the failure is fail-closed, not swallowed
            logger.error(
                "Scheduler %s: could not open the execution row %s (audit "
                "write FAILED): %s",
                self.source_id,
                execution_id,
                exc,
            )
            return False

    def _record_execution_complete(
        self, execution_id: str, status: str, error_message: str | None
    ) -> None:
        """Close the audit row."""
        if self._source_repo is None:
            return
        try:
            self._source_repo.record_execution_complete(
                execution_id=execution_id,
                status=status,
                error_message=error_message,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Scheduler %s: could not close the execution row %s: %s",
                self.source_id,
                execution_id,
                exc,
            )

    # ── Addendum A receipt writes (fail-soft, never wedges the fire) ───────
    # The adapter OBSERVES the durable dispatch and records the truthful
    # receipt. These helpers NEVER raise into the fire path — a receipt write
    # failure is logged, not fatal (the delivery itself already committed).

    async def _call_repo(self, method: Any, *args: Any, **kwargs: Any) -> Any:
        """Call a repo method off-loop, tolerating AsyncMock test doubles."""
        if method is None:
            return None
        if inspect.iscoroutinefunction(method):
            return await method(*args, **kwargs)
        return await asyncio.to_thread(method, *args, **kwargs)

    async def _write_receipt_dispatched(
        self, execution_id: str, instance_id: str, job_item_id: str | None
    ) -> None:
        """Open/advance the receipt to ``dispatched`` with durable handles."""
        repo = self._source_repo
        if repo is None or not hasattr(repo, "upsert_execution_dispatched"):
            return
        try:
            task_id: str | None = None
            task_repo = getattr(self._manager, "_task_repo", None)
            if task_repo is not None and job_item_id:
                task = await self._call_repo(
                    getattr(task_repo, "get_by_work_id", None), job_item_id
                )
                tid = getattr(task, "id", None)
                if isinstance(tid, str):
                    task_id = tid
            await self._call_repo(
                repo.upsert_execution_dispatched,
                self.source_id, execution_id, instance_id, task_id, job_item_id,
            )
        except Exception as exc:  # noqa: BLE001 — fail-soft
            logger.warning(
                "Scheduler %s: dispatched receipt write failed for %s: %s",
                self.source_id, execution_id, exc,
            )

    async def _write_receipt_never_started(
        self, execution_id: str, reason: str
    ) -> None:
        """Terminalize a fire that began no turn (NULL instance_id)."""
        repo = self._source_repo
        if repo is None or not hasattr(repo, "record_execution_never_started"):
            return
        try:
            await self._call_repo(
                repo.record_execution_never_started,
                self.source_id, execution_id, reason,
            )
        except Exception as exc:  # noqa: BLE001 — fail-soft
            logger.warning(
                "Scheduler %s: never-started receipt write failed for %s: %s",
                self.source_id, execution_id, exc,
            )

    async def _write_receipt_failed_to_dispatch(
        self, execution_id: str, reason: str
    ) -> None:
        """Terminalize a fire whose enqueue/claim path failed."""
        repo = self._source_repo
        if repo is None or not hasattr(repo, "record_execution_failed_to_dispatch"):
            return
        try:
            await self._call_repo(
                repo.record_execution_failed_to_dispatch,
                execution_id, reason, schedule_id=self.source_id,
            )
        except Exception as exc:  # noqa: BLE001 — fail-soft
            logger.warning(
                "Scheduler %s: failed-to-dispatch receipt write failed for %s: %s",
                self.source_id, execution_id, exc,
            )

    def _display_run_number(self, state: dict[str, Any]) -> int:
        """The occurrence number shown in the deferred body.

        ADR-8 (decisions.md DEC-20.2): the deferral is BLIND to the
        dispatch counter — ``_run_counter`` counts DIRECT dispatches only.
        The displayed number is therefore the counter + 1 (the occurrence
        this delivery carries) WITHOUT advancing the counter.
        """
        try:
            counter = int(state.get("_run_counter") or 0)
        except (TypeError, ValueError):
            counter = 0
        return counter + 1

    def _terminal_cap_disposition_already_recorded(
        self, episode_key: str | None
    ) -> bool:
        """Has THIS EPISODE's age-cap terminal disposition been recorded?

        H3(ii) idempotency guard, EPISODE-SCOPED (W-A): when the carrier
        CLEAR fails the episode lingers, and every recurring fire would
        otherwise write ANOTHER terminal ``failed`` row (a duplicated
        terminal disposition).

        The guard asks about the EPISODE, not about the latest row: it
        scans the recent execution rows for the newest TERMINAL row that
        carries the age-cap reason and suppresses the write ONLY when that
        row belongs to THIS episode (its ``since=`` episode key matches
        this episode's ``_defer_since``).  The latest-row-any predicate
        this replaces had two defects, both pinned:

        * an UNRELATED execution row landing between two breaches of the
          SAME episode hid the earlier terminal row, so the duplicate was
          written (the suppression missed);
        * a terminal row of an EARLIER episode suppressed a LATER
          episode's legitimate terminal (a false disposition: the new
          episode terminated SILENTLY, with no terminal row of its own).

        Conservative: a read failure answers ``False`` (the disposition is
        written — a duplicated row is better than a missing terminal
        record), and a terminal row WITHOUT an episode key never
        suppresses (it cannot be proven to be this episode's).
        """
        if self._source_repo is None:
            return False
        if not episode_key:
            # Without an episode key there is nothing to match against —
            # never suppress (the conservative direction).
            return False
        try:
            rows = self._source_repo.list_schedule_executions(
                self.source_id, limit=_AGE_CAP_GUARD_SCAN_LIMIT
            )
        except Exception as exc:  # noqa: BLE001 — fail toward WRITING the row
            logger.warning(
                "Scheduler %s: the execution-history lookup failed (%s) — the "
                "terminal age-cap row will be written (the guard cannot prove "
                "it is already recorded)",
                self.source_id,
                exc,
            )
            return False
        for row in rows or []:
            status = getattr(row, "status", None)
            message = getattr(row, "error_message", None) or ""
            if status != ExecutionStatus.FAILED.value:
                continue
            if _AGE_CAP_REASON_TOKEN not in message:
                continue
            # The newest TERMINAL age-cap row decides: it suppresses only
            # when it belongs to THIS episode.
            return _episode_key_from_reason(message) == episode_key
        return False

    async def _terminate_age_cap_episode(
        self,
        *,
        instance_id: str | None,
        max_age: int,
        age: float,
        what: str,
        episode_key: str | None = None,
    ) -> str:
        """Terminate the non-delivery episode VISIBLY (the age-cap legs).

        Consumes the occurrence + writes a terminal ``failed`` row (reason
        ``nondelivery_age_cap``) + a WARNING + CLEARS the carrier.  Shared
        by the two legs that share that disposition: case 1 (the pending
        delivery was abandoned) and case 3b (nothing will ever land).

        DO NOT UNIFY (decisions.md DEC-9 CRIT-1 part 4 — the two
        consumption grounds are DIFFERENT and must never be collapsed):
        ``refused_permanent`` normally means "a PERMANENT typed refusal at
        fire time" (the E1 confirmed-absence refusal) — it consumes because
        the CONDITION is permanent (keeping the intent alive would be a 5s
        spin against a dead target).  Here the SAME vocabulary value is
        overloaded for the age-cap TERMINAL disposition (the episode ends
        visibly; the reason token names the age cap, not a refusal).  The
        two grounds stay distinct in the CODE and in the REASON TOKEN:
        the E1 refusal carries the refusal reason, the age cap carries
        ``nondelivery_age_cap``.  (Promote-disclosure: the overload of
        the vocabulary value — not of the reason token — is disclosed at
        promote time.)

        The carrier fields the breach touches: ``_defer_since`` (cleared) ·
        ``_defer_message_id`` (cleared) · ``_defer_count`` (reset to 0) ·
        ``_defer_gen`` (NOT bumped — the breach never opens a fresh
        generation).

        ``episode_key`` is the episode's ``_defer_since`` — it is carried
        in the terminal row's reason so the episode-scoped idempotency
        guard (W-A) can tell THIS episode's terminal row from an earlier
        episode's.
        """
        cap_row_id = f"{_DEFERRED_EXECUTION_ID_PREFIX}{uuid.uuid4()}"
        # H3(ii) idempotency guard — evaluated BEFORE the row is opened, so
        # no half-written ('triggered') row is left behind when the
        # disposition is already on record.  W-A: the guard is scoped to
        # THIS EPISODE (its ``since=`` key), so an earlier episode's
        # terminal row can no longer suppress this episode's legitimate
        # terminal disposition.
        already_recorded = self._terminal_cap_disposition_already_recorded(
            episode_key
        )
        if not already_recorded and not self._record_execution_start(
            cap_row_id, instance_id
        ):
            # ASYMMETRY (R1 / DEC-4 row traceability): the DIRECT-DELIVERY
            # path fails CLOSED on an audit-write failure ONLY where R1's
            # fail-closed rule demands NO-DISPATCH (a dispatch without its
            # audit row is invisible — the original defect class).  The
            # age-cap TERMINATION has NOTHING to dispatch: its failure mode
            # is "RETRY THE TERMINATION", never "consume silently".  So: do
            # NOT consume, RETAIN the carrier, ERROR log, and let the 5s
            # loop retry — a transient DB failure recovers, a persistent one
            # re-attempts the VISIBLE termination on the next tick.
            logger.error(
                "Scheduler %s: the age-cap termination's audit row could not be "
                "written (audit_write_failed) — the occurrence is NOT consumed, "
                "the carrier is RETAINED and the termination is retried on the "
                "next tick (execution_id=%s)",
                self.source_id,
                cap_row_id,
            )
            self._fire_outcome = self.FIRE_OUTCOME_REARMED
            return self._fire_outcome
        if already_recorded:
            # H3(ii) idempotency guard: the terminal disposition is ALREADY
            # on record (the carrier clear failed and the episode lingers) —
            # the row is NOT written again (the consumption still happens:
            # the episode terminates either way).
            logger.warning(
                "Scheduler %s: the age-cap terminal disposition is already on "
                "record — no duplicate terminal row is written (the episode "
                "still terminates; reason=nondelivery_age_cap)",
                self.source_id,
            )
        else:
            self._record_execution_complete(
                cap_row_id,
                ExecutionStatus.FAILED.value,
                _age_cap_reason(episode_key),
            )
        # H3(ii): the carrier clear is GATED — on failure the episode
        # lingers, and the idempotency guard above keeps the terminal
        # disposition from being re-written on every recurring fire.
        await self._clear_episode()
        logger.warning(
            "Scheduler %s: non-delivery episode exceeded %ss (age=%.0fs) — %s; "
            "the occurrence is consumed and the carrier is CLEARED "
            "(reason=nondelivery_age_cap)",
            self.source_id,
            max_age,
            age,
            what,
        )
        # DO NOT UNIFY (decisions.md DEC-9 CRIT-1 part 4): this is the
        # vocabulary value the age-cap TERMINAL disposition borrows — the
        # E1 refusal's ground ("the condition is PERMANENT") and the age
        # cap's ground ("the episode ends visibly") are DIFFERENT and stay
        # distinct in the CODE (the reason token names the age cap:
        # ``nondelivery_age_cap``) — but the 5-value vocabulary is
        # R8-pinned, so the age cap shares the only consuming terminal
        # value.  The overload is disclosed at promote time.
        self._fire_outcome = self.FIRE_OUTCOME_REFUSED_PERMANENT
        return self._fire_outcome

    async def _handle_age_cap_breach(
        self, state: dict[str, Any], max_age: int, instance_id: str | None
    ) -> str | None:
        """The 24h non-delivery age cap — ONE rule, ONE token, THREE cases.

        [LEADER-RULED — Q1, the refined three-sub-case breach rule]

        ``nondelivery_age_cap`` (decisions.md DEC-9's cap block), refined:

        1. A PENDING delivery exists (``status IN ('ready','retrying')``) ->
           the guarded abandon -> CONSUME the occurrence + a terminal
           ``failed`` row (reason ``nondelivery_age_cap``) + a WARNING + the
           carrier CLEARED.  (The delivery was killed — it will never land.)
        2. NO pending delivery, but one is IN FLIGHT (a NON-TERMINAL Task
           whose ``message_id`` EQUALS this episode's ``_defer_message_id``
           — the SAME per-delivery stranded-delivery predicate) -> consume
           NOTHING, write NO failed row, RETAIN the carrier (ADJ-4: it WILL
           land).
        3. NO pending delivery AND nothing will land:
           3a. the marker's Task is terminal-COMPLETED -> the occurrence WAS
               DELIVERED -> CLEAR the carrier (this is the delivery-detection
               clear W8 had no home for), write NO failed row (a false failed
               row would be a lie) and apply the normal consumption
               semantics;
           3b. the marker's Task is terminal-FAILED or ABSENT, or there is
               NO marker at all (the delivery-less legs) -> TERMINATE
               VISIBLY: consume + a terminal ``failed`` row (reason
               ``nondelivery_age_cap``) + a WARNING + the carrier CLEARED.

        SUBSUMPTION (leader's note): case 3 subsumes "the delivery already
        landed" (3a — terminal completed), "the delivery died" (3b — terminal
        failed) and "there never was one" (3b — no marker).  All three
        terminate VISIBLY; none may spin.

        INVARIANT: never spin, AND never write a FALSE failed row — a breach
        disposition must be truthful about whether the alarm actually
        reached the caller.

        Returns the fire outcome when the breach was handled, ``None`` when
        the episode is still young.
        """
        since = state.get("_defer_since") or self._defer_since_in_memory
        if not since:
            return None
        try:
            since_dt = datetime.fromisoformat(str(since))
        except (TypeError, ValueError):
            return None
        if since_dt.tzinfo is None:
            since_dt = since_dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - since_dt).total_seconds()
        if age < max_age:
            return None

        marker = state.get("_defer_message_id") or None
        task = self._task_for_message(marker) if marker else None

        # ---- W3: the lookup RAISED — the state is UNKNOWN ----------------
        if task is _TASK_LOOKUP_FAILED:
            # The DB did not answer: "nothing is in flight" is NOT a
            # conclusion we may draw (it would write a FALSE failed row
            # for a possibly-live delivery).  Retain the carrier, warn and
            # retry on the next fire tick (the DB may recover).
            logger.warning(
                "Scheduler %s: non-delivery episode exceeded %ss (age=%.0fs) "
                "but the delivery state could not be read (task lookup "
                "failed) — the carrier is RETAINED, nothing is consumed and "
                "no failed row is written.",
                self.source_id,
                max_age,
                age,
            )
            self._fire_outcome = self.FIRE_OUTCOME_REARMED
            return self._fire_outcome

        task_status = getattr(task, "status", None)

        # ---- C2: the CLAIM-WINDOW cross-check, BEFORE any abandon -------
        # The claim window has BOTH a 'ready' message_queue row AND a
        # RUNNING Task: the delivery IS in flight and WILL land.  The
        # case-1-first ordering would abandon it, consume the occurrence
        # and write a terminal failed row for a delivery that lands — a
        # FALSE failed disposition — and clearing the carrier would orphan
        # the episode (ADJ-4's forbidden shape: a post-claim death would
        # then escape the cap entirely).  The cross-check uses the SAME
        # per-delivery Task predicate used at enqueue time.
        if task is not None and task_status in self._CLAIMED_TASK_STATUSES:
            logger.warning(
                "Scheduler %s: non-delivery episode exceeded %ss (age=%.0fs) "
                "but the delivery is CLAIMED (task=%s) — the carrier is "
                "RETAINED, nothing is consumed and no failed row is written.",
                self.source_id,
                max_age,
                age,
                task_status,
            )
            self._fire_outcome = self.FIRE_OUTCOME_REARMED
            return self._fire_outcome

        # ---- CASE 1 — a PENDING delivery exists -------------------------
        abandoned = False
        if marker:
            mq_repo = self._queue_repository()
            if mq_repo is not None:
                try:
                    abandoned = await asyncio.to_thread(
                        mq_repo.abandon_pending, marker
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "Scheduler %s: age-cap abandon failed for %s: %s",
                        self.source_id,
                        marker,
                        exc,
                    )
        if abandoned:
            return await self._terminate_age_cap_episode(
                instance_id=instance_id,
                max_age=max_age,
                age=age,
                what=(
                    "the pending delivery was abandoned and the occurrence "
                    "consumed"
                ),
                episode_key=since,
            )

        # ---- CASE 2 — a delivery is IN FLIGHT (it WILL land) -------------
        if marker and task is not None and task_status not in self._TERMINAL_TASK_STATUSES:
            logger.warning(
                "Scheduler %s: non-delivery episode exceeded %ss (age=%.0fs) "
                "but a delivery is IN FLIGHT (task=%s) — the carrier is "
                "RETAINED, nothing is consumed and no failed row is written.",
                self.source_id,
                max_age,
                age,
                task_status,
            )
            self._fire_outcome = self.FIRE_OUTCOME_REARMED
            return self._fire_outcome

        # ---- CASE 3a — the occurrence WAS DELIVERED ----------------------
        if marker and task_status == "completed":
            # The delivery landed: the episode is CLOSED.  Clear the
            # carrier (the delivery-detection clear W8 had no home for),
            # write NO failed row (it would be a lie — the alarm DID reach
            # the caller) and apply the normal consumption semantics.
            # H3: the clear is GATED — on failure the episode lingers and
            # the ERROR is logged (``episode_clear_failed``).
            await self._clear_episode()
            logger.warning(
                "Scheduler %s: non-delivery episode exceeded %ss (age=%.0fs) "
                "but the deferred delivery LANDED — the carrier is CLEARED, "
                "no failed row is written and the occurrence is consumed.",
                self.source_id,
                max_age,
                age,
            )
            self._fire_outcome = self.FIRE_OUTCOME_DEFERRED_DURABLE
            return self._fire_outcome

        # ---- CASE 3b — nothing will ever land ----------------------------
        return await self._terminate_age_cap_episode(
            instance_id=instance_id,
            max_age=max_age,
            age=age,
            what=(
                "nothing will ever land (the delivery died, or there never "
                "was one) — the episode terminates visibly"
            ),
            episode_key=since,
        )

    async def _coalesce_into(
        self,
        message_id: str,
        count: int,
        cap: int,
        instance_id: str,
        instance_status: str | None,
        reason: str,
        run_number: int,
    ) -> str:
        """Coalesce this fire into the LIVE pending delivery.

        ADR-1 / DEC-18: the coalescing path NEVER tears the pending
        delivery down and re-enqueues it (that check-then-act race can
        deliver TWICE).  It rewrites the still-pending row's body with a
        SINGLE-STATEMENT guarded UPDATE (``status IN ('ready','retrying')``
        — the W9 guard).

        Returns:
            ``"coalesced"`` — the delivery was rewritten (the fire is
            audited as a coalesced DEFERRED row);
            ``"rollover"`` — the guard matched no row (the delivery is gone
            -> the caller may roll over to a fresh generation);
            ``"skipped"`` — the body could NOT be written (the scrub
            failed).  The RAW body is never persisted; this fire is NOT
            dispatched again (the pending delivery is still live — a fresh
            enqueue would open a SECOND live delivery, an at-most-once
            breach) and the next fire retries.  NOTE: a skipped coalesce
            applies NO ``count_delta``, so the delivered body's occurrence
            count can under-report by one per scrub failure — the count
            CAP bounds the DISPLAY (the saturation marker), NOT the
            under-report (W-B).
        """
        mq_repo = self._queue_repository()
        if mq_repo is None:
            # W-C: there is no coalesce substrate at all, so there is NO
            # proof that the pending delivery is gone — the same epistemic
            # shape H1 removed.  Returning the PROOF token ("rollover")
            # here would authorise a fresh enqueue on a guess.
            return _COALESCE_WRITE_UNKNOWN
        new_count = min(count + 1, cap)
        body = self._format_deferred_message(new_count, cap, instance_status, run_number)
        # The scrub is a HARD gate: on a scrub failure the write is SKIPPED
        # entirely (the raw body is never persisted — the house scrub
        # doctrine).
        scrubbed = self._scrub_body(body, instance_id)
        if scrubbed is None:
            logger.error(
                "Scheduler %s: the coalesced body could not be scrubbed — the "
                "content write is SKIPPED (no raw body is persisted) and this "
                "fire is not re-dispatched (the pending delivery is still "
                "live); the next fire retries.",
                self.source_id,
            )
            return _COALESCE_SKIPPED
        # W4: the metadata carries the SUBSTITUTED ``deferred-`` execution
        # id of the row THIS fire writes.
        deferred_exec_id = f"{_DEFERRED_EXECUTION_ID_PREFIX}{uuid.uuid4()}"
        metadata = self._deferred_metadata(deferred_exec_id, new_count, instance_status)
        try:
            ok = await asyncio.to_thread(
                mq_repo.update_ready_content,
                message_id,
                scrubbed,
                metadata,
            )
        except Exception as exc:  # noqa: BLE001
            # H1: the write outcome is UNKNOWN — we have NO rowcount proof
            # that the row is gone.  An unknown write outcome is NOT proof
            # of no-row: the pending delivery may still be live, so this
            # must NOT be returned as _COALESCE_ROLLOVER (which authorises
            # a fresh enqueue = a SECOND live delivery).  The caller skips
            # the fire (the pending delivery is left untouched) and retries
            # on the next tick — the age cap bounds it.
            logger.error(
                "Scheduler %s: coalesce_write_unknown — the coalescing write for "
                "%s FAILED (%s); the write outcome is UNKNOWN (not proof that "
                "the row is gone) — no fresh enqueue is opened, the pending "
                "delivery is left untouched and the next fire retries",
                self.source_id,
                message_id,
                exc,
            )
            return _COALESCE_WRITE_UNKNOWN
        if not ok:
            return _COALESCE_ROLLOVER
        # The count is committed to the carrier (the authoritative counter).
        if not await self._apply_defer_state(count_delta=1, count_cap=cap):
            # H3 (the unnamed call sites are gated too): the delivery was
            # ALREADY rewritten (the body stands) — the carrier write only
            # lost the COUNT, so the delivered body may under-report the
            # occurrence count.  W-B: the count FREEZES and under-reports
            # by one per failed commit; the COUNT CAP bounds the DISPLAY
            # (the saturation marker), NOT the under-report.  Conservative
            # and non-destructive: the delivery is not touched.
            logger.error(
                "Scheduler %s: carrier_count_update_failed — the coalesced "
                "occurrence count could not be committed to the carrier; the "
                "delivery was rewritten (the delivered body may under-report "
                "the count — the count freezes and under-reports by one per "
                "failed commit; the count cap bounds the DISPLAY, not the "
                "under-report)",
                self.source_id,
            )
        # One DEFERRED audit row per coalesced fire (the row cost is
        # disclosed — plan §(f) under-disclosure 2).
        # W1: the audit-row write failure must not make the fire INVISIBLE
        # (DEC-4 row traceability) — it is recorded as a gap.
        if not self._record_execution_start(deferred_exec_id, instance_id):
            logger.error(
                "Scheduler %s: the coalesced fire's audit row could not be "
                "written — the fire is AUDIT-GAP (DEC-4 row traceability); "
                "the delivery itself was coalesced (execution_id=%s).",
                self.source_id,
                deferred_exec_id,
            )
        self._record_execution_complete(
            deferred_exec_id, ExecutionStatus.DEFERRED.value, reason
        )
        logger.warning(
            "Scheduler %s: deferred fire coalesced into the pending delivery "
            "%s (count=%s, target=%s)",
            self.source_id,
            message_id,
            new_count,
            instance_id,
        )
        return _COALESCE_COALESCED

    async def _notify_fire_notice(
        self,
        *,
        metadata: dict,
        recipient_instance_id: str,
        job_id: str | None,
        message_id: str | None,
    ) -> None:
        """Best-effort creator notice at a successful dispatch site.

        Single never-raise call into the notify module — ALL field
        extraction happens inside its guarded body (F2: nothing in the
        wedge regions may raise). Both dispatch sites (direct + deferred
        durable finalization) funnel through here so the two cannot drift.
        """
        await _schedule_fire_notify_mod.notify_schedule_fire(
            self._manager,
            schedule_config=getattr(self.config, "config", None),
            metadata=metadata,
            recipient_instance_id=recipient_instance_id,
            label=getattr(self.config, "name", None),
            target_agent=self._agent,
            instance_mode=self._instance_mode,
            recurrence=self._schedule_type,
            job_id=job_id,
            message_id=message_id,
            target_instance_id=recipient_instance_id,
        )

    async def _defer_delivery(
        self,
        execution_id: str,
        instance_id: str,
        instance_status: str | None,
        reason: str,
    ) -> str:
        """Defer the scheduled alarm to the PINNED caller.

        The target is resolved by the busy check (``_is_instance_active``)
        — or, on the semaphore-timeout path, by the read-only
        ``_resolve_deferrable_target()`` — the mapper is NEVER re-entered
        at defer time (architect §3.1: the mapper's mapping-miss branch is
        the only stranger-spawn surface).

        The busy fire's ``execution_id`` parameter is deliberately unused:
        the deferred audit row mints its own ``deferred-`` id (see the
        ``_deferred_metadata`` contract).

        Returns the ``_fire_outcome`` for this fire.
        """
        if self._source_repo is None or self._manager is None:
            # No substrate for a durable delivery (the adapter is used in
            # isolation in some unit tests) — the caller keeps the legacy
            # skip behaviour.
            self._fire_outcome = self.FIRE_OUTCOME_FAILED
            return self._fire_outcome

        cap, _max_age = self._defer_bounds()
        state = self._defer_state()
        gen = int(state.get("_defer_gen") or 0)
        count = int(state.get("_defer_count") or 0)
        marker = state.get("_defer_message_id") or None
        run_number = self._display_run_number(state)

        # NOTE (C1 — SINGLE EVALUATION SITE): the age-cap breach is NOT
        # evaluated here.  It is evaluated EXACTLY ONCE per fire, at the top
        # of ``_emit_scheduled_message`` — the carrier opens at FIVE sites
        # (the deferral, the audit-write failure, the enqueue exception, the
        # taskless enqueue and the semaphore re-arm) and only ONE of them is
        # on this path, so a second evaluation site would both duplicate
        # the work and risk a double consumption.

        # (B) COALESCE into the live delivery.
        if marker:
            live = self._delivery_task_is_live(marker)
            if live is _LIVENESS_UNKNOWN:
                # H2: the liveness read did not answer — UNKNOWN, not "not
                # live".  Opening a fresh generation here would mint a
                # SECOND live delivery while the pending one may still be
                # live.  Skip the fire (the pending delivery is left
                # untouched) and retry on the next tick — the age cap
                # bounds it (the token ``liveness_read_unknown`` was
                # logged by the read itself).
                await self._open_episode()
                self._fire_outcome = self.FIRE_OUTCOME_REARMED
                return self._fire_outcome
            if live:
                coalesce_result = await self._coalesce_into(
                    marker, count, cap, instance_id, instance_status, reason, run_number
                )
                if coalesce_result == _COALESCE_COALESCED:
                    self._fire_outcome = self.FIRE_OUTCOME_DEFERRED_DURABLE
                    return self._fire_outcome
                if coalesce_result == _COALESCE_SKIPPED:
                    # The body could not be scrubbed -> the content write was
                    # SKIPPED (the raw body is never persisted).  This fire is
                    # NOT re-dispatched: the pending delivery is still live and
                    # a fresh enqueue would open a SECOND live delivery (an
                    # at-most-once breach).  The outcome is non-consuming; the
                    # next fire retries.
                    await self._open_episode()
                    self._fire_outcome = self.FIRE_OUTCOME_FAILED
                    return self._fire_outcome
                if coalesce_result == _COALESCE_WRITE_UNKNOWN:
                    # H1: the coalescing write's outcome is UNKNOWN (not
                    # proof that the row is gone).  NO fresh enqueue is
                    # opened (the pending delivery may still be live), the
                    # pending delivery is left untouched and the next fire
                    # retries — the age cap bounds it.
                    await self._open_episode()
                    self._fire_outcome = self.FIRE_OUTCOME_REARMED
                    return self._fire_outcome
                # ROLLOVER (rowcount 0 — the row was claimed / consumed / gone).
                logger.info(
                    "Scheduler %s: the deferred delivery %s is gone — rolling over "
                    "to a fresh generation",
                    self.source_id,
                    marker,
                )

        # (C) ENQUEUE — the first fire of a generation, a rollover, or the
        # marker-miss fallback.
        if marker:
            # ROLLOVER: the marker points at a delivery that is gone -> a
            # NEW generation (new key, the count resets to 1).
            key_gen = gen + 1
            bump_gen = True
            reset_count = True
        elif gen >= 1:
            # MARKER-MISS FALLBACK (architect R3 / DEC-18 item 4): the
            # marker write was lost (the crash window) but a live delivery
            # may still exist.  Enqueueing under the CURRENT generation key
            # produces a DEDUP HIT that returns the KEPT ``message_id``
            # (``instance_messaging`` returns the original id, never the
            # phantom's) -> persist it -> the next coalesce corrects the
            # kept body.  NO loss, NO duplicate.
            key_gen = gen
            bump_gen = False
            reset_count = False
        else:
            key_gen = 1
            bump_gen = True
            reset_count = True

        deferred_exec_id = f"{_DEFERRED_EXECUTION_ID_PREFIX}{uuid.uuid4()}"
        key = self._deferred_idempotency_key(key_gen)
        body = self._format_deferred_message(1, cap, instance_status, run_number)
        metadata = self._deferred_metadata(deferred_exec_id, 1, instance_status)

        # ROW FIRST (L-1 / DEC-18): the audit row is INSERTed BEFORE the
        # dispatch — the fail-closed ordering.
        if not self._record_execution_start(deferred_exec_id, instance_id):
            # §15.8 (L-1): an audit-row write failure FAILS CLOSED — the
            # dispatch does NOT happen (NO enqueue), the outcome is
            # NON-consuming (``failed``), the episode carrier opens (as on
            # every other non-delivery leg) and the schedule re-arms on the
            # existing 5s cadence.  The alarm is never silently dispatched
            # without its audit row.
            await self._open_episode()
            self._fire_outcome = self.FIRE_OUTCOME_FAILED
            logger.error(
                "Scheduler %s: the DEFERRED audit row could not be written "
                "(audit_write_failed) — the dispatch is REFUSED (no enqueue); "
                "the alarm is NOT consumed and the schedule re-arms",
                self.source_id,
            )
            return self._fire_outcome
        # The scrub is a HARD gate here too: the RAW body is never
        # persisted (the house scrub doctrine).  On a scrub failure the
        # dispatch does NOT happen.
        scrubbed = self._scrub_body(body, instance_id)
        if scrubbed is None:
            self._record_execution_complete(
                deferred_exec_id,
                ExecutionStatus.FAILED.value,
                "scrub_failed: the body could not be scrubbed; no dispatch",
            )
            await self._open_episode()
            self._fire_outcome = self.FIRE_OUTCOME_FAILED
            logger.error(
                "Scheduler %s: the deferred body could not be scrubbed — the "
                "dispatch is REFUSED (no enqueue, no raw body persisted); the "
                "alarm is NOT consumed and the schedule re-arms",
                self.source_id,
            )
            return self._fire_outcome
        # schedule-fire-watch (F2, leader adjudication 2026-12-01 @
        # 06ea33c33): arm the CREATOR's terminal-event watch for the
        # DEFERRED delivery under the SAME D2 identity gate as the direct
        # lane (:3460-3474 shape) — self-alarm (creator == the deferral
        # target) ⇒ nothing armed; a reuse_instance mapping re-armed onto
        # a DIFFERENT instance ⇒ armed (the work runs elsewhere and the
        # creator must learn the outcome). Placed AFTER the audit row and
        # AFTER the scrub refusal point, IMMEDIATELY BEFORE the enqueue —
        # the D7 ordering (the arm precedes the dispatch-bus notify that
        # fires INSIDE enqueue). BINDING FENCES: the branch-(B) coalescing
        # above is UNTOUCHED (a fire with a live marker still returns
        # before this point ⇒ no enqueue ⇒ NO arm, NO row — one watch per
        # minted deferred JobItem); key generation, metadata, the
        # audit-row-first ordering, the scrub gate and every guard below
        # are byte-unchanged; a watch defect must NEVER flip the fire to
        # FAILED.
        deferred_arming = None
        try:
            deferred_arming = await _schedule_fire_watch_mod.arm_creator_watch(
                self._manager,
                schedule_config=getattr(self.config, "config", None),
                recipient_instance_id=instance_id,
            )
        except Exception as arm_exc:
            logger.warning(
                f"schedule fire-watch deferred arming skipped (fire "
                f"continues): deferred_exec_id={deferred_exec_id}, "
                f"error={arm_exc}"
            )
            deferred_arming = None
        defer_enqueue_kwargs: dict = {}
        if deferred_arming is not None and deferred_arming.armed:
            defer_enqueue_kwargs["work_id"] = deferred_arming.job_id
        try:
            result = await self._manager.enqueue_message_job(
                instance_id=instance_id,
                message=scrubbed,
                source="scheduler",
                priority=self._priority,
                metadata=metadata,
                idempotency_key=key,
                **defer_enqueue_kwargs,
            )
            # sched-fire-watch (F2): settle the creator's watch against
            # the substrate's answer through the SHARED helper — the SAME
            # settle the direct lane runs (genuine dedup ⇒ re-point;
            # masquerade ⇒ drop; otherwise ⇒ kept; the DEFERRED lane's
            # deliberate terminal-bypass reports dedup_arm=None ⇒ the
            # fresh row IS the live delivery ⇒ the row is KEPT). Runs
            # BEFORE the durable-evidence lookup, in its own try/except,
            # never-raise — the fire continues regardless.
            if deferred_arming is not None:
                try:
                    await _schedule_fire_watch_mod.settle_creator_watch(
                        self._manager,
                        arming=deferred_arming,
                        enqueue_result=result,
                    )
                except Exception as settle_exc:
                    logger.warning(
                        f"schedule fire-watch deferred settle skipped (fire "
                        f"continues): deferred_exec_id={deferred_exec_id}, "
                        f"armed_job_id={deferred_arming.job_id}, "
                        f"error={settle_exc}"
                    )
        except Exception as exc:  # noqa: BLE001 — the failure leg is terminal
            # L-1 consequence (a): the row completes FAILED, the one-shot is
            # NOT consumed, and the intent survives (re-arm).
            self._record_execution_complete(
                deferred_exec_id,
                ExecutionStatus.FAILED.value,
                f"defer_enqueue_failed: {exc}",
            )
            await self._open_episode()
            self._fire_outcome = self.FIRE_OUTCOME_FAILED
            logger.error(
                "Scheduler %s: the deferred enqueue failed (%s) — the alarm "
                "was NOT consumed and the schedule re-arms",
                self.source_id,
                exc,
            )
            return self._fire_outcome

        # DURABLE EVIDENCE (R2 / Blocking 1): a PENDING Task whose
        # ``message_id`` EQUALS the id THIS enqueue returned.  A real
        # ``message_id`` alone is NOT evidence — the question-pause marker
        # window produces a real id with NO Task.
        message_id = getattr(result, "message_id", None)
        task = None
        task_repo = self._task_repository()
        if task_repo is not None and message_id:
            try:
                task = await asyncio.to_thread(task_repo.get_by_message, message_id)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Scheduler %s: durable-evidence lookup failed for %s: %s",
                    self.source_id,
                    message_id,
                    exc,
                )
                task = None
        task_status = getattr(task, "status", None)
        if task is None or task_status != "pending":
            # TASK-LESS ENQUEUE (R7 / Blocking 1): the enqueue returned a
            # real id but left NO PENDING Task -> the delivery is STRANDED
            # (a 'ready' row with no Task never drains).  Classify it
            # ``failed`` / ``taskless_enqueue``, clean the row up, consume
            # NOTHING and re-arm.
            residue = ""
            mq_repo = self._queue_repository()
            if mq_repo is not None and message_id:
                try:
                    await asyncio.to_thread(mq_repo.delete, message_id)
                except Exception as exc:  # noqa: BLE001
                    residue = (
                        f" (the stranded message_queue row {message_id} could "
                        f"not be deleted: {exc})"
                    )
                    logger.warning(
                        "Scheduler %s: taskless enqueue cleanup failed for %s: %s",
                        self.source_id,
                        message_id,
                        exc,
                    )
            self._record_execution_complete(
                deferred_exec_id,
                ExecutionStatus.FAILED.value,
                "taskless_enqueue",
            )
            await self._open_episode()
            self._fire_outcome = self.FIRE_OUTCOME_FAILED
            logger.warning(
                "Scheduler %s: the deferred enqueue left NO pending Task "
                "(taskless_enqueue) — the delivery was not created%s; the "
                "alarm is NOT consumed and the schedule re-arms",
                self.source_id,
                residue,
            )
            return self._fire_outcome

        # DURABLE — persist the marker, the generation and the count.
        # H3: the carrier write is GATED — the DELIVERY is durable either
        # way (the PENDING Task is the durable evidence), so a failed
        # carrier write must not suppress it; but the episode is then
        # UNTRACKED (the 24h age cap cannot fire on it) and the fire must
        # be LOUD about it.  The in-memory clock keeps the cap able to
        # terminate the episode for this adapter's lifetime.
        now_iso = datetime.now(timezone.utc).isoformat()
        if not await self._apply_defer_state(
            count_delta=1,
            count_cap=cap,
            gen_delta=1 if bump_gen else 0,
            reset_count=reset_count,
            set_message_id=message_id,
            set_since=now_iso,
        ):
            # B1: SET-IF-ABSENT — the in-memory clock measures the age of
            # the FIRST failed carrier write and ACCUMULATES from there.  A
            # plain overwrite would re-stamp it on every ~5s re-arm tick,
            # so the visible age would stay below the cap FOREVER and the
            # bound this clock exists to provide would be ZERO.
            self._defer_since_in_memory = self._defer_since_in_memory or now_iso
            logger.error(
                "Scheduler %s: carrier_marker_write_failed — the deferred "
                "delivery's marker could not be persisted; the episode is "
                "UNTRACKED (the 24h age cap is kept alive by the in-memory "
                "clock, whose age ACCUMULATES from the FIRST failed carrier "
                "write, for this adapter's lifetime) — the delivery itself is "
                "durable",
                self.source_id,
            )
        self._record_execution_complete(
            deferred_exec_id, ExecutionStatus.DEFERRED.value, reason
        )
        logger.warning(
            "Scheduler %s: scheduled fire DEFERRED to the pinned caller %s "
            "(status=%s, message_id=%s, generation=%s, reason=%s)",
            self.source_id,
            instance_id,
            instance_status,
            message_id,
            key_gen,
            reason,
        )
        self._fire_outcome = self.FIRE_OUTCOME_DEFERRED_DURABLE

        # schedule-fire-notify (T4): single never-raise call at the deferred
        # durable finalization (after the durable-evidence check).
        await self._notify_fire_notice(
            metadata=metadata,
            recipient_instance_id=instance_id,
            job_id=getattr(result, "job_id", None),
            message_id=message_id,
        )

        return self._fire_outcome

    async def _open_episode(self) -> bool:
        """Open (or continue) the NON-DELIVERY episode carrier.

        ``_defer_since`` is SET-IF-ABSENT (the repository's COALESCE
        semantics) at the FIRST non-delivery outcome of ANY kind — defer ·
        re-arm · direct-failure · taskless-enqueue (decisions.md DEC-9's
        ONE enumeration / DEC-22).

        H3(i) — the write is GATED, not swallowed: on failure the episode
        is UNTRACKED (the 24h age cap cannot fire on it), so the caller
        must be LOUD about it.  The IN-MEMORY clock below keeps the cap
        able to fire for the adapter's lifetime (without it a broken
        carrier write would produce an unbounded 5s re-arm spin — the
        reviewer's H3(i) hazard).  The clock is SET-IF-ABSENT (B1): its age
        ACCUMULATES from the FIRST failed carrier write, so the cap really
        can trip on an untracked episode.  Delivery-first: the deferred
        delivery is still enqueued when the enqueue path itself works (a
        different write may succeed), but the fire is never silently
        "tracked".

        Returns:
            ``True`` when the carrier was written, ``False`` when the
            episode is UNTRACKED (the token ``episode_open_failed``).
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        ok = await self._apply_defer_state(set_since=now_iso)
        if not ok:
            # The episode is untracked in the DB — keep an in-memory clock
            # so the age cap can still terminate it (the bound).  B1:
            # SET-IF-ABSENT — the clock's age ACCUMULATES from the FIRST
            # failed carrier write; a plain overwrite would re-stamp it on
            # every re-arm tick and the age would never reach the cap.
            self._defer_since_in_memory = self._defer_since_in_memory or now_iso
            logger.error(
                "Scheduler %s: episode_open_failed — the non-delivery episode "
                "could not be OPENED in the carrier; the episode is UNTRACKED "
                "(the 24h age cap is kept alive by the in-memory clock, whose "
                "age ACCUMULATES from the FIRST failed carrier write, for this "
                "adapter's lifetime)",
                self.source_id,
            )
            return False
        # The DB is authoritative again — the in-memory fallback retires.
        self._defer_since_in_memory = None
        return True

    async def _clear_episode(self) -> bool:
        """Close the episode carrier (a delivered occurrence).

        H3(ii) — GATED, not swallowed: on failure the carrier lingers, so
        the terminal disposition could be re-written on every recurring
        fire.  The idempotency guard in ``_terminate_age_cap_episode``
        (the episode-scoped check before writing the terminal row — W-A)
        keeps that from duplicating rows.

        Returns:
            ``True`` when the carrier was cleared, ``False`` on a write
            failure (the token ``episode_clear_failed``).
        """
        ok = await self._apply_defer_state(
            clear_since=True, clear_message_id=True, reset_count=True
        )
        if not ok:
            logger.error(
                "Scheduler %s: episode_clear_failed — the carrier could not be "
                "CLEARED; the episode lingers (the terminal disposition is "
                "guarded against duplication by the episode-scoped check)",
                self.source_id,
            )
            return False
        self._defer_since_in_memory = None
        return True

    async def _acquire_execution_slot(
        self,
        timeout: float,
        execution_id: str,
        *,
        defer_target: tuple[str, str | None] | None = None,
        scheduled: bool = False,
    ) -> bool:
        """Try to acquire execution semaphore with timeout.

        Returns True if slot acquired, False if timed out.

        R9 (decisions.md DEC-2 / ADR-10): the semaphore-timeout skip fires
        BEFORE the reuse check, so it is reachable for EVERY instance_mode
        (probe P5).  On the SCHEDULED path it therefore has TWO branches:

        1. a deferrable target (reuse-mode with a resolvable mapping) ->
           DEFER to the pinned caller (the identical mechanism as the busy
           branch);
        2. no deferrable target (new_instance / no mapping) -> RE-ARM: the
           execution row is written (start -> complete, ``deferred`` + a
           reason), the one-shot is NEVER consumed, the non-delivery episode
           carrier is opened (DEC-22) and the branch takes the MANDATORY 5s
           sleep (the re-arm cadence — a past-due one-shot re-triggers
           immediately, so without the sleep this is a hot loop).

        The MANUAL trigger twin keeps its immediate-execution semantics
        (DEC-3's disclosed non-goal): it passes no deferrable target and
        keeps the legacy SKIPPED callback.
        """
        if self._execution_semaphore is None:
            logger.error("Scheduler not properly initialized")
            return False

        try:
            await asyncio.wait_for(
                self._execution_semaphore.acquire(),
                timeout=timeout
            )
            logger.debug(f"Acquired execution slot: {execution_id}")
            return True
        except asyncio.TimeoutError:
            if scheduled:
                if defer_target is not None:
                    # Branch 1 — DEFER to the pinned caller.
                    instance_id, instance_status = defer_target
                    await self._defer_delivery(
                        execution_id,
                        instance_id,
                        instance_status,
                        reason="semaphore_timeout: max concurrent executions reached",
                    )
                    return False
                if self._source_repo is not None and self._manager is not None:
                    # Branch 2 — RE-ARM (never consume silently).
                    await self._rearm_after_semaphore_timeout(execution_id)
                    return False
            # Legacy path (the manual twin, or an adapter without the
            # delivery substrate): the historical SKIPPED callback.
            logger.warning(
                f"Skipping execution {execution_id}: max concurrent executions reached "
                f"(running={self._running_executions}, max={self._max_concurrent})"
            )
            if self._execution_callback:
                try:
                    self._execution_callback(
                        execution_id=execution_id,
                        schedule_id=self.source_id,
                        status=ExecutionStatus.SKIPPED.value,
                        instance_id=None,
                        error_message="Max concurrent executions reached",
                    )
                except Exception as e:
                    logger.warning(f"Execution callback error: {e}")
            return False

    async def _rearm_after_semaphore_timeout(self, execution_id: str) -> None:
        """The semaphore no-target branch: RE-ARM (R9 / DEC-2 branch 2).

        The execution row is written (start -> complete) with status
        ``deferred`` and a reason, the one-shot is NEVER consumed, the
        non-delivery episode carrier is opened (DEC-22 — the re-arm leg is
        under the 24h age cap too) and the branch takes the MANDATORY 5s
        sleep (the re-arm cadence).
        """
        rearm_id = f"{_DEFERRED_EXECUTION_ID_PREFIX}{uuid.uuid4()}"
        reason = "semaphore_timeout: max concurrent executions reached; re-armed"
        # Addendum A: the REAL fire began no turn — leave a truthful
        # ``never-started`` receipt on its execution_id (NULL instance_id is
        # permitted ONLY with an explicit never-started/failed-to-dispatch
        # status). The re-arm's synthetic row below is a separate audit row.
        await self._write_receipt_never_started(execution_id, reason)
        # W2: the audit-row write failure must not make the fire INVISIBLE
        # (DEC-4 row traceability) — it is recorded as a gap.
        if not self._record_execution_start(rearm_id, None):
            logger.error(
                "Scheduler %s: the re-armed fire's audit row could not be "
                "written — the fire is AUDIT-GAP (DEC-4 row traceability; "
                "rearm_id=%s).",
                self.source_id,
                rearm_id,
            )
        self._record_execution_complete(
            rearm_id, ExecutionStatus.DEFERRED.value, reason
        )
        await self._open_episode()
        self._fire_outcome = self.FIRE_OUTCOME_REARMED
        self._rearm_cadence_slept = True
        logger.warning(
            "Scheduler %s: the execution slot was saturated and no deferrable "
            "target exists — the schedule RE-ARMS (the one-shot is not "
            "consumed; reason=%s)",
            self.source_id,
            reason,
        )
        # The MANDATORY re-arm cadence (mirrors the PAST_LATENESS_CAP
        # pattern): a past-due one-shot returns ``now`` from
        # ``_get_next_trigger_time`` -> without the sleep this is a 0.2 Hz
        # hot loop.
        await asyncio.sleep(SCHEDULER_ERROR_RETRY_S)

    def _resolve_deferrable_target(self) -> tuple[str, str | None] | None:
        """READ-ONLY resolution of the pinned caller (R9 / DEC-2 / W5).

        Resolves the bound instance id WITHOUT re-entering
        ``mapper.get_or_create_instance`` — the mapper's mapping-miss
        branch is the only stranger-spawn surface (architect §3.1).  A
        resolution that would otherwise create or spawn is treated as "no
        deferrable target" -> branch 2 (RE-ARM).
        """
        if self._instance_mode != SchedulerInstanceMode.REUSE_INSTANCE:
            return None
        if not self._source_repo or not self._instance_repo:
            return None
        try:
            mapping = self._source_repo.get_instance_mapping(
                self.source_id, self.source_id
            )
        except Exception as exc:  # noqa: BLE001 — a read failure is not fatal
            logger.warning(
                "Scheduler %s: mapping read failed: %s", self.source_id, exc
            )
            return None
        if not mapping:
            return None
        instance_id = getattr(mapping, "agent_instance_id", None)
        if not instance_id:
            return None
        try:
            instance = self._instance_repo.get(instance_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Scheduler %s: instance read failed for %s: %s",
                self.source_id,
                instance_id,
                exc,
            )
            return None
        if not instance:
            return None
        return instance_id, getattr(instance, "status", None)
    
    async def _execute_run(
        self,
        execution_id: str,
        trigger_type: str,
        *,
        semaphore_held: bool = False,
        condition_detail: str | None = None,
    ) -> dict[str, Any]:
        """Shared execution logic for scheduled and manual triggers.
        
        Args:
            execution_id: Unique execution identifier
            trigger_type: "scheduled" or "manual"
            semaphore_held: True when the CALLER already holds the
                execution slot (the fire path: ``_emit_scheduled_message``
                / ``_execute_trigger`` acquire it through
                ``_acquire_execution_slot``). False means the caller does
                NOT hold it — the slot is acquired HERE so the release in
                the ``finally`` stays BALANCED.

                The supervisor's re-dispatch used to call this method
                directly (no acquire) while the ``finally`` released the
                slot anyway: an ``asyncio.Semaphore`` over-release does
                not raise, so the adapter's concurrency cap was inflated
                by one per re-drive, forever (the verifier measured
                1 → 2). Acquiring here makes acquire/release symmetric
                for EVERY caller.
            condition_detail: Optional SCHEDULE METRIC CONDITION detail
                (the ``{"condition": …}`` payload) recorded on THIS
                fire's row at the ``triggered`` start write — "why did
                this fire?" rides the fire's own ledger row. Fire-scoped
                CALL parameter (never an instance attribute: concurrent
                fires would cross-contaminate rows); ``None`` (the
                default) keeps every pre-existing caller's behaviour
                byte-for-byte (redrive / supersede pass nothing).

        Returns:
            A truthful outcome dict — ``{"status": "dispatched",
            "instance_id": ..., "job_item_id": ...}`` when the durable
            dispatch landed, ``{"status": "no_dispatch"/"failed", ...}``
            otherwise. The re-drive path needs the handles to write a
            truthful receipt.
        
        Queue routing is ONLY for "scheduled" triggers with project_id configured.
        Manual triggers always use immediate execution (deliberate design).
        """
        # The slot discipline — symmetric acquire/release for EVERY caller.
        acquired_here = False
        if not semaphore_held:
            if self._execution_semaphore is None:
                logger.warning(
                    "Scheduler %s: no execution semaphore — the run %s is "
                    "NOT started (the adapter is not initialized)",
                    self.source_id, execution_id,
                )
                return {"status": "no_dispatch", "error": "no_semaphore"}
            try:
                await asyncio.wait_for(
                    self._execution_semaphore.acquire(),
                    timeout=SCHEDULER_SEMAPHORE_TIMEOUT_S,
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "Scheduler %s: execution %s could not take an execution "
                    "slot within %ss — the run is NOT started",
                    self.source_id, execution_id, SCHEDULER_SEMAPHORE_TIMEOUT_S,
                )
                return {"status": "no_dispatch", "error": "semaphore_timeout"}
            acquired_here = True

        dispatch_info: dict[str, Any] = {}
        self._running_executions += 1
        logger.debug(f"Starting execution {execution_id}, running={self._running_executions}")
        
        try:
            # Call execution callback with triggered status. The condition
            # detail (when the metric-condition gate passed this fire)
            # rides the row's ``error_message`` from birth — the registry
            # callback stores it at INSERT (record_execution_start(detail=...)).
            if self._execution_callback:
                try:
                    self._execution_callback(
                        execution_id=execution_id,
                        schedule_id=self.source_id,
                        status=ExecutionStatus.TRIGGERED.value,
                        instance_id=None,
                        error_message=condition_detail,
                    )
                except Exception as e:
                    logger.warning(f"Execution callback error: {e}")
            
            # Determine instance mode and run number
            run_number: int | None = None
            if self._instance_mode == SchedulerInstanceMode.REUSE_INSTANCE:
                if self._source_repo:
                    run_number = self._source_repo.increment_scheduler_run_counter(self.source_id)
                    if run_number is None:
                        run_number = 1
                else:
                    run_number = 1
                logger.info(f"reuse_instance mode: run_number={run_number} for {self.source_id}")
            
            # Format message based on session mode
            if self._instance_mode == SchedulerInstanceMode.REUSE_INSTANCE and run_number:
                formatted_message = self._format_continuation_message(self._message_content, run_number)
            else:
                formatted_message = self._message_content
            
            # Determine force_new_instance flag
            force_new_instance = self._instance_mode == SchedulerInstanceMode.NEW_INSTANCE
            
            # Build metadata
            # INVARIANT (W9, READ-ONLY COMMENT — the firing-path fence
            # forbids any functional edit here): the metadata key path
            # `scheduler.execution_id` is the CONTRACT between this adapter
            # and the supervisor's delivery-lineage legs. BOTH the claim's
            # portable guard and the classifier's leg-B predicate read this
            # path, and the classifier's PG-only JSON narrowing is OR-ed
            # with the portable LIKE so the two legs cannot diverge on any
            # dialect. If this path is ever RENAMED or MOVED, the lineage
            # legs and the claim guard must be re-derived together — a
            # silent rename would make the classifier and the claim
            # disagree about whether a fire delivered.
            metadata = {
                "scheduler": {
                    "execution_id": execution_id,
                    "trigger_type": trigger_type,
                    "trigger_time": datetime.now(self._timezone).isoformat(),
                    "instance_mode": self._instance_mode.value,
                    "run_number": run_number,
                },
                "agent": self._agent,
                "force_new_instance": force_new_instance,
            }
            
            # Add schedule details to metadata for scheduled triggers
            if trigger_type == "scheduled":
                if self._schedule_type == self.SCHEDULE_TYPE_CRON:
                    metadata["scheduler"]["schedule_type"] = self._schedule_type
                    metadata["scheduler"]["cron_expression"] = self._cron_expression
                elif self._schedule_type == self.SCHEDULE_TYPE_INTERVAL:
                    metadata["scheduler"]["schedule_type"] = self._schedule_type
                    metadata["scheduler"]["interval_seconds"] = self._interval_seconds
                elif self._schedule_type == self.SCHEDULE_TYPE_ONE_TIME:
                    metadata["scheduler"]["schedule_type"] = self._schedule_type
                    metadata["scheduler"]["run_at"] = self._run_at.isoformat()
            
            # Route through inline message-Job dispatch (scheduled only).
            # Phase 5 (cutover): the inline path is the only path; the
            # legacy TASK-job poll-loop was removed.
            #
            # b3 PROJECT-HOLE FIX (v4 §7(b)): the durable job-queue route
            # is the ONLY route that produces a supervised delivery
            # (MessageQueue + Task + JobItem + execution receipt). It used
            # to be gated on ``_project_id`` or REUSE_INSTANCE, so an
            # unscoped NEW_INSTANCE fire silently fell through to
            # ``_execute_immediate`` (the registry ``on_message`` handler)
            # with NO job-queue and NO receipt linkage — the unsupervised
            # spawn class. ``InstanceMapper.get_or_create_instance`` does
            # NOT take a project id; it scopes by ``source_id`` and takes
            # ``force_new`` for NEW_INSTANCE. So NO project id is needed to
            # take the durable route, and we do NOT fabricate one (the
            # SEED's project choice is the architect's §4.3 / leader's
            # adjudication — never the adapter's). The ONLY precondition
            # is a live ``_manager`` (without one there is no dispatch
            # substrate at all — the legacy immediate path remains for
            # manager-less harnesses and MANUAL triggers).
            if trigger_type == "scheduled" and self._manager is not None:
                dispatch_info = await self._route_via_job_queue(
                    execution_id, formatted_message, metadata
                ) or {}
            else:
                await self._execute_immediate(execution_id, formatted_message, metadata)

        except asyncio.CancelledError:
            logger.info(f"Execution cancelled: {execution_id}")
            # The receipt write is SKIPPED here (the fire never reached its
            # dispatch): the row rests at the legacy ``triggered`` state —
            # an OPEN state the supervisor now selects (the stale class),
            # so the fire is repairable instead of invisible.
            raise  # finally still runs, semaphore released
        except BoundCallerRefusal as refusal:
            # CRIT-1 (decisions.md DEC-9): the mapper's TYPED refusal is
            # classified, NOT swallowed by the blanket handler below.
            # ``refused_permanent`` is a TERMINAL outcome: the condition is
            # PERMANENT (the bound caller is CONFIRMED gone), so the
            # one-shot IS consumed — keeping the intent alive would be a 5s
            # spin against a dead target, not a safety property.  The
            # end-state (a ``failed`` row carrying the refusal reason +
            # the consumption) is IDENTICAL to the blanket path's; only the
            # vocabulary differs.
            logger.warning(
                "Scheduled fire %s refused: %s — the one-shot is consumed "
                "(outcome=%s)",
                execution_id,
                getattr(refusal, "reason", str(refusal)),
                self.FIRE_OUTCOME_REFUSED_PERMANENT,
            )
            self._fire_outcome = self.FIRE_OUTCOME_REFUSED_PERMANENT
            dispatch_info = {
                "status": "failed",
                "error": str(getattr(refusal, "reason", refusal)),
            }
            if self._execution_callback:
                try:
                    self._execution_callback(
                        execution_id=execution_id,
                        schedule_id=self.source_id,
                        status=ExecutionStatus.FAILED.value,
                        instance_id=None,
                        error_message=str(getattr(refusal, "reason", refusal)),
                    )
                except Exception as cb_error:
                    logger.warning(f"Execution callback error: {cb_error}")
            # A terminal disposition CLOSES the non-delivery episode (the
            # carrier clears on a delivered occurrence OR a terminal
            # disposition — decisions.md DEC-9's cap block).
            await self._clear_episode()
        except Exception as e:
            logger.error(f"Failed to execute {trigger_type} message: {execution_id}, error={e}", exc_info=True)
            self._fire_outcome = self.FIRE_OUTCOME_FAILED
            dispatch_info = {"status": "failed", "error": str(e)}
            if self._execution_callback:
                try:
                    self._execution_callback(
                        execution_id=execution_id,
                        schedule_id=self.source_id,
                        status=ExecutionStatus.FAILED.value,
                        instance_id=None,
                        error_message=str(e),
                    )
                except Exception as cb_error:
                    logger.warning(f"Execution callback error: {cb_error}")
        finally:
            self._running_executions -= 1
            logger.debug(f"Execution {execution_id} finished, running={self._running_executions}")
            if self._execution_semaphore and (semaphore_held or acquired_here):
                # BALANCED release: the slot is released exactly once —
                # by whoever acquired it (the caller's slot when
                # ``semaphore_held`` is True, ours when we acquired it).
                self._execution_semaphore.release()
        if dispatch_info.get("instance_id"):
            return {
                "status": "dispatched",
                "instance_id": dispatch_info.get("instance_id"),
                "job_item_id": dispatch_info.get("job_item_id"),
            }
        return {
            "status": dispatch_info.get("status") or "no_dispatch",
            "error": dispatch_info.get("error"),
        }

    async def redrive_execution(self, execution_id: str) -> dict[str, Any]:
        """Guarded re-dispatch entrypoint (the supervisor's instance-less leg).

        The fire path's guard chain, in the SAME order as
        ``_emit_scheduled_message``:

          1. the age-cap coverage (READ-ONLY — see the note below),
          2. the deferrable-target resolution (read-only): a BUSY pinned
             caller is never double-driven,
          3. the SEMAPHORE ACQUIRE — the fire path's slot discipline. The
             concurrency cap is NEVER inflated by a re-drive (the old
             direct ``_execute_run`` call released a slot it never
             acquired; an ``asyncio.Semaphore`` over-release does not
             raise, so the cap grew by one per re-drive, forever),
          4. ``_execute_run`` — the real dispatch.

        Returns a truthful outcome dict:

          * ``{"status": "redriven", "instance_id": ..., "job_item_id":
            ...}`` — the fire was dispatched (a turn started);
          * ``{"status": "refused", "error": ...}`` — NOTHING was
            dispatched (the caller keeps the row's prior truthful status
            and the cap bounds the retries).
        """
        if self._execution_semaphore is None:
            return {"status": "refused", "error": "adapter_not_initialized"}

        # (1) The age-cap coverage — READ-ONLY.
        #     The age-cap BREACH handler is evaluated at EXACTLY ONE site
        #     (the fire path — DEC-19's single-evaluation-site rule): a
        #     second evaluation site would duplicate the work and risk a
        #     double consumption of the occurrence. The re-drive therefore
        #     only READS the carrier's age and refuses to resurrect an
        #     episode that is already past its cap; the VISIBLE terminal
        #     disposition stays with the fire path's breach handler.
        try:
            _cap, max_age = self._defer_bounds()
        except Exception:  # noqa: BLE001 — bootstrap-safety
            _cap, max_age = 16, 86400
        since = None
        try:
            state = self._defer_state()
            since = state.get("_defer_since") or self._defer_since_in_memory
        except Exception:  # noqa: BLE001 — the read is best-effort
            since = None
        if since:
            try:
                since_dt = datetime.fromisoformat(str(since))
            except (TypeError, ValueError):
                since_dt = None
            if since_dt is not None:
                if since_dt.tzinfo is None:
                    since_dt = since_dt.replace(tzinfo=timezone.utc)
                age = (datetime.now(timezone.utc) - since_dt).total_seconds()
                if age >= max_age:
                    logger.warning(
                        "Scheduler %s: the re-drive of %s is REFUSED — the "
                        "non-delivery episode is already past its %ss cap "
                        "(age=%.0fs); the fire path owns the visible "
                        "terminal disposition",
                        self.source_id, execution_id, max_age, age,
                    )
                    return {
                        "status": "refused",
                        "error": f"age_cap_exceeded:{int(age)}s",
                    }

        # (2) The deferrable-target resolution (READ-ONLY — the mapper is
        #     never re-entered). A BUSY pinned caller is never
        #     double-driven: the re-drive refuses and the row keeps its
        #     truthful status (the cap bounds the retries).
        defer_target = self._resolve_deferrable_target()
        if defer_target is not None:
            target_instance_id, target_status = defer_target
            # B41 — the re-drive must never deliver onto a superseded target.
            if self._instance_is_superseded(target_instance_id):
                logger.warning(
                    "Scheduler %s: the re-drive of %s is REFUSED — the "
                    "pinned caller %s is superseded",
                    self.source_id,
                    execution_id,
                    target_instance_id[:8],
                )
                return {"status": "refused", "error": "superseded_target"}
            if target_status in (
                InstanceStatus.RUNNING.value,
                InstanceStatus.WAITING.value,
                InstanceStatus.WAITING_CHILDREN.value,
            ):
                logger.info(
                    "Scheduler %s: the re-drive of %s is REFUSED — the "
                    "pinned caller %s is %s (never double-driven)",
                    self.source_id, execution_id, target_instance_id,
                    target_status,
                )
                return {
                    "status": "refused",
                    "error": f"pinned_caller_busy:{target_status}",
                }

        # (3) The execution slot — the SAME discipline as the fire path.
        try:
            await asyncio.wait_for(
                self._execution_semaphore.acquire(),
                timeout=SCHEDULER_SEMAPHORE_TIMEOUT_S,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "Scheduler %s: the re-drive of %s could not take an "
                "execution slot within %ss — nothing was dispatched",
                self.source_id, execution_id, SCHEDULER_SEMAPHORE_TIMEOUT_S,
            )
            return {"status": "refused", "error": "semaphore_timeout"}

        # (4) The dispatch. ``semaphore_held=True`` — WE hold the slot and
        #     ``_execute_run``'s finally releases it exactly once.
        try:
            run_outcome = await self._execute_run(
                execution_id, "scheduled", semaphore_held=True,
            )
        except asyncio.CancelledError:
            return {"status": "refused", "error": "cancelled"}
        if (
            isinstance(run_outcome, dict)
            and run_outcome.get("status") == "dispatched"
            and run_outcome.get("instance_id")
        ):
            return {
                "status": "redriven",
                "instance_id": run_outcome.get("instance_id"),
                "job_item_id": run_outcome.get("job_item_id"),
                "execution_id": execution_id,
            }
        return {
            "status": "refused",
            "error": (run_outcome or {}).get("error") or "no_dispatch",
        }

    async def _route_via_job_queue(self, execution_id: str, formatted_message: str, metadata: dict) -> dict[str, Any]:
        """Route scheduled execution through the inline message-Job path.

        Phase 5 (cutover): the inline path is the ONLY path. Get/create
        the instance via :class:`InstanceMapper`, then enqueue the
        message-Job via :meth:`InstanceManager.enqueue_message_job`.
        This creates a ``JobItem`` mirror alongside the ``Task`` row
        and dispatches inline (no poll-loop wait). The legacy TASK-job
        poll-loop path through :meth:`JobQueueService.enqueue` was
        removed in Phase 5 — messages must always carry a JobItem now
        so the public facade can read both sides of the union.

        Returns:
            The durable dispatch handles — ``{"instance_id": ...,
            "job_item_id": ...}`` — so the caller (and the supervisor's
            re-drive leg) can write a TRUTHFUL receipt: a ``dispatched``
            receipt always carries the instance handle (A.1).
        """
        try:
            agent_id = self._agent
            if not agent_id:
                agent_id = metadata.get("agent")

            assert agent_id is not None and agent_id != "", "agent_id must be set"
            registry = get_registry()
            resolved_agent_id = registry.resolve_to_id(agent_id)
            if resolved_agent_id:
                agent_id = resolved_agent_id

            assert self._manager is not None, (
                "InstanceManager is required for the inline message-Job dispatch path"
            )

            # Phase 5 (cutover): inline path is the only path. Reuses the
            # same mapper pattern as the external-source chokepoint so
            # the mapping lifecycle (mapping check, stale-mapping
            # recovery, force_new handling) is identical.
            from daemon.sources.mapper import InstanceMapper

            # self._source_repo is SQLModelSourceRepository at
            # runtime (the constructor accepts the abstract
            # SourceRepository type for testability); cast through
            # type ignore since the LSP can't narrow the union.
            mapper = InstanceMapper(self._source_repo, self._manager)  # type: ignore[arg-type]
            force_new = self._instance_mode == SchedulerInstanceMode.NEW_INSTANCE
            instance_id = await mapper.get_or_create_instance(
                source_id=self.source_id,
                external_user_id=self.source_id,
                agent_id=agent_id,
                force_new=force_new,
                dispatch_intent=build_intent(
                    "schedule-fire",
                    "scheduler-new-instance",
                    "scheduler",
                    # A0 follow-up: the stamp key uses the REAL per-fire
                    # identity — the ``execution_id`` argument of this
                    # route — not a shape-guessed getattr chain. The old
                    # chain read ``self._run_at`` (None for cron/interval
                    # fires, set only for one-time / chain re-arms) and
                    # then ``self.execution_id`` (NO such attribute on the
                    # adapter), so EVERY recurring fire minted the
                    # degenerate literal ``scheduler:{sid}:slot:slot`` and
                    # the lane's stamp-key join conflated them. Two
                    # different executions now carry two different keys.
                    key_for_schedule(self.source_id, execution_id),
                    900,
                ),
            )

            # D4 idempotency — R1 (fix/post-outage-recovery b2): the
            # SLOT-STABLE key for a ONE-TIME fire (a chain row is a
            # one-time fire with a ``chain`` block).
            #
            # The slot is the fire's scheduled instant
            # (``self._run_at``), NOT the per-fire ``execution_id``: a
            # per-execution key mints a FRESH key for every re-fire, and
            # the crash window (the chain re-arm / source-disable write
            # commits AFTER the delivery) replays the SAME slot on the
            # next boot — a fresh key there means a SECOND delivery.
            #
            # Semantics:
            #   * the SAME slot re-fired while the prior JobItem is LIVE
            #     → the SAME key → a GENUINE dedup hit → the substrate
            #     collapses onto the prior row → at-most-once holds
            #     across the restart (the crash-window guard);
            #   * the SAME slot re-fired when the prior JobItem is
            #     already DONE/DEAD → the substrate's terminal fallback
            #     re-inserts under a synthetic suffix (the masquerade) →
            #     F1(b) classifies and compensates → the phantom prelude
            #     and the orphan fallback JobItem are cancelled → ONE
            #     net delivery;
            #   * a CHAIN row's re-arm rewrites ``self._run_at`` to the
            #     next week's instant → a NEW slot → a NEW key (the
            #     weekly fire is a different slot, not a duplicate).
            #
            # RECURRING fires (cron / interval) emit NO key: they have
            # no stable slot, and a constant key across recurring fires
            # would collapse the whole schedule into one JobItem →
            # silent schedule death (architecture §1.3).
            enqueue_kwargs: dict = {}
            if (
                self._schedule_type == self.SCHEDULE_TYPE_ONE_TIME
                and self._run_at is not None
            ):
                enqueue_kwargs["idempotency_key"] = (
                    _scheduler_direct_idempotency_key(
                        self.source_id, self._run_at.isoformat()
                    )
                )

            # ── Proposal B PR1 — scheduler lane mint (lane 9) ──────────────
            # The mint SITE is wired HERE — the scheduler's own
            # dispatch/enqueue point (``_route_via_job_queue`` is the
            # path that produces the durable delivery: MessageQueue +
            # Task + JobItem). The wiring exists so the eventual
            # product ruling flip is a ONE-ENV change with the site
            # already in place (proposal-b §2.2 lane 9:
            # ``founding_source=scheduler``, commissioner NULL —
            # the daemon identity stops "anchoring like a human" by
            # becoming an honest recorded founder).
            #
            # INERT BY DEFAULT (standing product ruling: lane 9 stays
            # BARE): BOTH gates must open — the mode ladder must not
            # be ``off`` AND ``ENSEMBLE_MISSION_RECORDS_SCHEDULER_MINT``
            # must be explicitly set. With the default configuration
            # the site is skipped ENTIRELY (no env read, no service
            # call, no kwarg added → byte-identical pre-PR1 behavior).
            # Fail-OPEN wrapper: a records-side failure never breaks
            # the schedule.
            if _scheduler_mint_armed():
                _mission_id = await asyncio.to_thread(
                    resolve_or_mint_fail_open,
                    getattr(self._manager, "mission_record_service", None),
                    instance_id,
                    "scheduler",
                    founding_source="scheduler",
                )
                if _mission_id:
                    enqueue_kwargs["mission_id"] = _mission_id

            # schedule-fire-watch (sched-fire-watch D7 / I-3): arm the
            # CREATOR's terminal-event watch BEFORE the job becomes
            # dispatchable (the dispatch-bus notify fires INSIDE
            # enqueue), so the watch cannot miss a fast-failing job.
            # ``arm_creator_watch`` pre-generates the work id and the
            # ``work_id`` passthrough below binds the SAME id to BOTH
            # Task.work_id and JobItem.job_id (I-1) — the watch key and
            # the fire's durable handle are one id. Identity gate lives
            # in the watch module (D2): no creator ⇒ nothing armed;
            # creator == recipient (reuse_instance self-alarm) ⇒ nothing
            # armed. Fail-open: a watch defect must NEVER flip the fire
            # to FAILED — the fire proceeds exactly as before.
            arming = None
            try:
                arming = await _schedule_fire_watch_mod.arm_creator_watch(
                    self._manager,
                    schedule_config=getattr(self.config, "config", None),
                    recipient_instance_id=instance_id,
                )
                if arming.armed:
                    enqueue_kwargs["work_id"] = arming.job_id
            except Exception as arm_exc:
                logger.warning(
                    f"schedule fire-watch arming skipped (fire continues): "
                    f"execution_id={execution_id}, error={arm_exc}"
                )
                arming = None

            result = await self._manager.enqueue_message_job(
                instance_id=instance_id,
                message=formatted_message,
                source="scheduler",
                priority=self._priority,
                images=None,  # scheduler does not currently pass images
                metadata=metadata,
                **enqueue_kwargs,
            )

            # sched-fire-watch (D7 dedup arm — F1 settle): settle the
            # creator's watch against the substrate's answer through the
            # SHARED helper (schedule_fire_watch.settle_creator_watch):
            #   * genuine dedup (authoritative id != armed id) ⇒ the watch
            #     is re-pointed onto the authoritative id;
            #   * masquerade (the compensation cancelled the phantom
            #     fallback re-insert that carries OUR mint) ⇒ the watch is
            #     DROPPED — a row keyed on the cancelled phantom would
            #     revive the creator with a spurious [JOB_EVENT] for a
            #     fire that never happened;
            #   * otherwise ⇒ kept.
            # The helper is never-raise; the try/except below is defence in
            # depth (the fire continues regardless). One armed watch per
            # fire.
            if arming is not None:
                try:
                    await _schedule_fire_watch_mod.settle_creator_watch(
                        self._manager,
                        arming=arming,
                        enqueue_result=result,
                    )
                except Exception as settle_exc:
                    logger.warning(
                        f"schedule fire-watch settle skipped (fire continues): "
                        f"execution_id={execution_id}, armed_job_id={arming.job_id}, "
                        f"error={settle_exc}"
                    )

            logger.info(
                f"Scheduled job enqueued (inline): source={self.source_id}, "
                f"execution_id={execution_id}, instance_id={instance_id[:8]}..., "
                f"job_id={result.job_id}, message_id={result.message_id[:8] if result.message_id else None}"
            )

            # schedule-fire-notify (T4): single never-raise call at the
            # direct dispatch site (F2: nothing in the wedge region raises).
            await self._notify_fire_notice(
                metadata=metadata,
                recipient_instance_id=instance_id,
                job_id=getattr(result, "job_id", None),
                message_id=getattr(result, "message_id", None),
            )

            # Addendum A: the durable dispatch leaves a truthful OPEN
            # receipt with the Task/JobItem handles. This REPLACES the old
            # ``queued`` callback — ``queued`` is a transient dispatch-phase
            # state that must never be the resting state an operator reads;
            # ``dispatched`` (with handles) is the open state.
            await self._write_receipt_dispatched(
                execution_id,
                instance_id,
                getattr(result, "job_id", None),
            )
            return {
                "instance_id": instance_id,
                "job_item_id": getattr(result, "job_id", None),
            }
        except Exception as e:
            logger.error(f"Failed to queue scheduled job: {execution_id}, error={e}", exc_info=True)
            # Addendum A: an enqueue/claim failure terminalizes the receipt
            # truthfully (NULL instance_id is permitted WITH this status).
            await self._write_receipt_failed_to_dispatch(execution_id, str(e))
            # Don't call callback here - let _execute_run's outer exception handler
            # call it to avoid double-callback for the same execution_id
            raise

    async def _execute_immediate(self, execution_id: str, formatted_message: str, metadata: dict) -> None:
        """Execute immediately (manual triggers always use this path)."""
        incoming = IncomingMessage(
            external_user_id=self.source_id,
            content=formatted_message,
            source_id=self.source_id,
            metadata=metadata,
            message_type="scheduled",
        )
        
        await self._emit_message(incoming)
        
        logger.info(
            f"Message executed (immediate): source={self.source_id}, "
            f"execution_id={execution_id}, agent={self._agent}"
        )
        
        if self._execution_callback:
            try:
                self._execution_callback(
                    execution_id=execution_id,
                    schedule_id=self.source_id,
                    status=ExecutionStatus.COMPLETED.value,
                    instance_id=self.source_id,
                    error_message=None,
                )
            except Exception as e:
                logger.warning(f"Execution callback error: {e}")
    
    # ── SCHEDULE METRIC CONDITIONS — the gate (module sched-metric-gate) ──
    # The gate sits at the TOP of the fire path (``_emit_scheduled_message``,
    # BEFORE ``_resolve_deferrable_target`` / the age cap / the semaphore /
    # ``_execute_run``) so a refused condition produces NO instance row, NO
    # message_queue row, NO Task row, NO turn — the ONLY durable trace of
    # the tick is the ONE ``schedule_executions`` row written here.
    # NEVER move the gate below ``_execute_run``, after the semaphore, or
    # into the ``_instance_mode`` branches: any later placement has already
    # minted side effects (and the slot discipline) before the decision.

    async def _write_condition_outcome(
        self, execution_id: str, status: str, detail: str | None
    ) -> None:
        """Write ONE terminal condition-outcome ledger row (fail-soft).

        The write is a receipt, never a decision: a FAILED write is logged
        LOUDLY and the caller still refuses to fire on skip/error. This
        helper NEVER raises into the fire loop.
        """
        repo = self._source_repo
        if repo is None or not hasattr(repo, "record_condition_outcome"):
            logger.error(
                "Scheduler %s: condition outcome %s for %s could NOT be "
                "recorded (no source_repo / no record_condition_outcome) — "
                "the tick is still refused, but the ledger row is MISSING",
                self.source_id,
                status,
                execution_id,
            )
            return
        try:
            await self._call_repo(
                repo.record_condition_outcome,
                schedule_id=self.source_id,
                execution_id=execution_id,
                status=status,
                detail=detail,
            )
        except Exception as exc:  # noqa: BLE001 — fail-soft, never into the loop
            logger.error(
                "Scheduler %s: condition outcome write FAILED for %s "
                "(status=%s): %s — the tick is still refused, but the "
                "ledger row is MISSING",
                self.source_id,
                execution_id,
                status,
                exc,
            )

    async def _condition_gate(self, execution_id: str) -> tuple[bool, str | None]:
        """The metric-condition gate — decide whether this fire may proceed.

        Returns ``(proceed, condition_detail)``:

        * ``(True, None)`` — no condition configured (byte-for-byte
          today's behaviour; the evaluator is NEVER called);
        * ``(True, <{"condition": …} json>``) — the condition evaluated
          to ``fire``; the JSON rides the fire's OWN row via
          ``_execute_run(..., condition_detail=...)``;
        * ``(False, None)`` — skip or error: ONE terminal
          ``schedule_executions`` row (``skipped_by_condition`` /
          ``condition_error``) was written and NOTHING else happened.

        The evaluation runs OFF-LOOP (``asyncio.to_thread``) under an
        outer ``asyncio.wait_for`` bound of the evaluator's own timeout
        plus slack, so a stalled metric provider can never stall the
        scheduler tick (the evaluator's internal hard timeout fires
        first; this bound is the seatbelt around the handoff itself).
        """
        # No condition configured and no stored validation error: the
        # byte-for-byte legacy path — do NOT even import the evaluator.
        if self._condition is None and self._condition_error is None:
            return (True, None)

        # A malformed condition (recorded at config-parse time): every
        # tick records a loud ``condition_error`` row — never a silent
        # skip, never a fire.
        if self._condition_error is not None:
            detail = {
                "decision": "error",
                "reason": "condition_validation_error",
                "code": self._condition_error,
                "resolution": "skipped",
            }
            logger.error(
                "Scheduler %s: fire %s REFUSED by condition gate "
                "(config validation error code=%s)",
                self.source_id,
                execution_id,
                self._condition_error,
            )
            await self._write_condition_outcome(
                execution_id,
                ExecutionStatus.CONDITION_ERROR.value,
                await self._condition_detail_json(detail),
            )
            return (False, None)

        try:
            _sc = _schedule_condition_module()
        except Exception as imp_exc:  # noqa: BLE001 — fail-closed, loud
            logger.error(
                "Scheduler %s: fire %s REFUSED — the schedule-condition "
                "evaluator is UNAVAILABLE (%s: %s)",
                self.source_id,
                execution_id,
                type(imp_exc).__name__,
                imp_exc,
            )
            await self._write_condition_outcome(
                execution_id,
                ExecutionStatus.CONDITION_ERROR.value,
                await self._condition_detail_json({
                    "decision": "error",
                    "reason": "evaluator_unavailable",
                    "resolution": "skipped",
                }),
            )
            return (False, None)

        try:
            decision = await asyncio.wait_for(
                asyncio.to_thread(_sc.evaluate, self._condition),
                timeout=_sc.DEFAULT_TIMEOUT_S + _CONDITION_GATE_SLACK_S,
            )
        except asyncio.TimeoutError:
            logger.error(
                "Scheduler %s: fire %s REFUSED — the condition evaluation "
                "exceeded its bound (%ss); the tick is not stalled",
                self.source_id,
                execution_id,
                _sc.DEFAULT_TIMEOUT_S + _CONDITION_GATE_SLACK_S,
            )
            await self._write_condition_outcome(
                execution_id,
                ExecutionStatus.CONDITION_ERROR.value,
                await self._condition_detail_json({
                    "decision": "error",
                    "reason": "evaluation_timeout",
                    "timeout_s": _sc.DEFAULT_TIMEOUT_S + _CONDITION_GATE_SLACK_S,
                    "resolution": "skipped",
                }),
            )
            return (False, None)
        except Exception as eval_exc:  # noqa: BLE001 — the evaluator raised
            logger.error(
                "Scheduler %s: fire %s REFUSED — the condition evaluation "
                "RAISED (%s: %s)",
                self.source_id,
                execution_id,
                type(eval_exc).__name__,
                eval_exc,
            )
            await self._write_condition_outcome(
                execution_id,
                ExecutionStatus.CONDITION_ERROR.value,
                await self._condition_detail_json({
                    "decision": "error",
                    "reason": "evaluation_raised",
                    "error": f"{type(eval_exc).__name__}: {eval_exc}",
                    "resolution": "skipped",
                }),
            )
            return (False, None)

        detail_json_text = await self._condition_detail_json(
            getattr(decision, "detail", None) or {}
        )
        decision_value = getattr(decision, "decision", "error")
        if decision_value == "fire":
            logger.info(
                "Scheduler %s: condition gate PASSED for fire %s (%s)",
                self.source_id,
                execution_id,
                detail_json_text[:200],
            )
            return (True, detail_json_text)
        if decision_value == "skip":
            logger.info(
                "Scheduler %s: fire %s SKIPPED by condition gate (%s)",
                self.source_id,
                execution_id,
                detail_json_text[:200],
            )
            await self._write_condition_outcome(
                execution_id,
                ExecutionStatus.SKIPPED_BY_CONDITION.value,
                detail_json_text,
            )
            return (False, None)
        # "error" (and anything unrecognised — fail-closed): the metric
        # could not be read; refuse the fire and record WHY.
        logger.error(
            "Scheduler %s: fire %s REFUSED — condition decision=%s (%s)",
            self.source_id,
            execution_id,
            decision_value,
            detail_json_text[:200],
        )
        await self._write_condition_outcome(
            execution_id,
            ExecutionStatus.CONDITION_ERROR.value,
            detail_json_text,
        )
        return (False, None)

    async def _condition_detail_json(self, detail: dict) -> str | None:
        """Serialize a condition detail through the evaluator's writer.

        Never raises: a serialization failure degrades to ``None`` (the
        ledger row then carries no detail, but the decision itself is
        unaffected — logged loudly). The ``{"condition": …}`` sentinel
        prefix is what the repository's completion-time preservation keys
        on; a degraded ``None`` simply keeps today's clear semantics.
        """
        try:
            _sc = _schedule_condition_module()
            text = _sc.detail_json(dict(detail or {}))
            if not text.startswith(_CONDITION_DETAIL_SENTINEL):
                # Cross-module contract guard: the repository's
                # completion-time preservation keys on the sentinel prefix;
                # a drifted evaluator payload would silently lose the
                # "why did this fire?" answer at completion. Loud, but the
                # DECISION is unaffected — the text still rides the row.
                logger.warning(
                    "Scheduler %s: condition detail payload does NOT start "
                    "with the %r sentinel — the completion-time preservation "
                    "will not recognize this row",
                    self.source_id,
                    _CONDITION_DETAIL_SENTINEL,
                )
            return text
        except Exception as exc:  # noqa: BLE001 — decoration must never gate the decision
            logger.warning(
                "Scheduler %s: condition detail serialization failed (%s: %s) "
                "— the ledger row carries no detail",
                self.source_id,
                type(exc).__name__,
                exc,
            )
            return None

    async def _emit_scheduled_message(self) -> None:
        """Emit the scheduled message to the message handler.

        If project_id is configured and JobQueueService is available, routes
        through the job queue. Otherwise, uses immediate execution.

        The BUSY branch no longer DROPS the alarm (commission
        ``scheduler-deferred-alarm-delivery``): the fire becomes a DURABLE
        PENDING delivery to the pinned caller (a PENDING Task + a
        MessageQueue row + a JobItem) and is recorded in
        ``schedule_executions`` as ``deferred``.
        """
        execution_id = str(uuid.uuid4())
        # The per-fire outcome (DEC-9 CRIT-1) — reset for every fire.
        self._fire_outcome = self.FIRE_OUTCOME_DIRECT
        self._rearm_cadence_slept = False

        # ── THE METRIC-CONDITION GATE — FIRST, ABOVE EVERY SIDE EFFECT ──
        # (commission schedule-metric-conditions, module sched-metric-gate)
        # This placement IS load-bearing: the gate runs BEFORE
        # ``_resolve_deferrable_target``, the age-cap block, the
        # semaphore acquire and ``_execute_run``, so a refused condition
        # (skip / error / timeout / malformed config) produces NO
        # instance row, NO message_queue row, NO Task row, NO turn — the
        # ONLY durable trace of the tick is the ONE
        # ``schedule_executions`` row the gate itself writes. The
        # ``condition_detail`` (when the gate PASSES) is carried into
        # ``_execute_run`` as a fire-scoped parameter — NEVER through an
        # instance attribute, which concurrent fires would
        # cross-contaminate. A schedule WITHOUT a condition never enters
        # the gate's evaluator (byte-for-byte today's behaviour).
        proceed, condition_detail = await self._condition_gate(execution_id)
        if not proceed:
            return

        # R9 / W5: the deferrable target is resolved READ-ONLY at the
        # call site — the mapper is never re-entered (its mapping-miss
        # branch is the only stranger-spawn surface).
        defer_target = self._resolve_deferrable_target()

        # ── THE AGE CAP — THE SINGLE EVALUATION SITE (C1) ────────────────
        # DEC-19: the deferral bounds are checked at FIRE TICKS ONLY (no
        # polling loop).  The breach check is evaluated EXACTLY ONCE per
        # fire, HERE — before the semaphore acquire and before the busy
        # check — because the carrier OPENS at FIVE sites (the deferral,
        # the audit-write failure, the enqueue exception, the taskless
        # enqueue and the semaphore re-arm) and only ONE of them is on the
        # deferral path: the re-arm and the direct-failure legs never
        # re-enter ``_defer_delivery``.  A SECOND evaluation site would
        # duplicate the work and risk a double consumption (the carrier
        # clears on a breach, so a re-entry would no-op at best).
        #
        # The instance id is the PINNED caller when the read-only mapping
        # resolution found one; the re-arm leg has none BY CONSTRUCTION —
        # the resolution has ALREADY run above (its result is passed into
        # ``_acquire_execution_slot``) and that branch is reached only when
        # it returned ``None`` — no deferrable target exists.  The
        # case-3b/c disposition needs no instance.
        _cap, max_age = self._defer_bounds()
        breach = await self._handle_age_cap_breach(
            self._defer_state(),
            max_age,
            defer_target[0] if defer_target else None,
        )
        if breach is not None:
            # The episode terminated visibly — the fire is over (the
            # outcome carries the consumption decision).
            return

        # Try to acquire semaphore with timeout
        if not await self._acquire_execution_slot(
            SCHEDULER_SEMAPHORE_TIMEOUT_S,
            execution_id,
            defer_target=defer_target,
            scheduled=True,
        ):
            return

        semaphore_held = True
        try:
            # Check if mapped instance is still active (for reuse_instance mode)
            if self._instance_mode == SchedulerInstanceMode.REUSE_INSTANCE:
                is_active, instance_id, instance_status = self._is_instance_active()
                # B28/B41 — a superseded target is NOT reusable. Refuse the
                # fire PERMANENTLY (never None=RE-ARM, never defer) before
                # _execute_run, so no turn lands on the superseded row. This
                # also covers the crash-window RUNNING-but-fenced row that
                # would otherwise be treated as busy and deferred.
                if instance_id and self._instance_is_superseded(instance_id):
                    self._fire_outcome = self.FIRE_OUTCOME_REFUSED_PERMANENT
                    logger.warning(
                        "Scheduler %s: scheduled fire %s REFUSED — the bound "
                        "instance %s is superseded (outcome=%s)",
                        self.source_id,
                        execution_id,
                        instance_id[:8],
                        self._fire_outcome,
                    )
                    if self._execution_callback:
                        try:
                            self._execution_callback(
                                execution_id=execution_id,
                                schedule_id=self.source_id,
                                status=ExecutionStatus.FAILED.value,
                                instance_id=instance_id,
                                error_message="superseded_target",
                            )
                        except Exception as e:
                            logger.warning(
                                f"Execution callback error: {e}"
                            )
                    return
                if is_active and instance_id:
                    if self._source_repo is not None and self._manager is not None:
                        # DEFERRAL (R1..R7): the busy caller RECEIVES the
                        # alarm as a durable pending delivery — it is never
                        # dropped, and the fire is audited.
                        await self._defer_delivery(
                            execution_id,
                            instance_id,
                            instance_status,
                            reason=(
                                f"busy_caller: instance still {instance_status}"
                            ),
                        )
                        return  # finally still runs, releases semaphore
                    # Legacy path (an adapter without the delivery
                    # substrate): the historical skip.
                    logger.warning(
                        f"Deferred delivery unavailable for scheduled execution "
                        f"{execution_id}: instance {instance_id} is still "
                        f"{instance_status} (reuse_instance mode)"
                    )
                    if self._execution_callback:
                        try:
                            self._execution_callback(
                                execution_id=execution_id,
                                schedule_id=self.source_id,
                                status=ExecutionStatus.SKIPPED.value,
                                instance_id=instance_id,
                                error_message=f"Instance still {instance_status}",
                            )
                        except Exception as e:
                            logger.warning(f"Execution callback error: {e}")
                    return  # finally still runs, releases semaphore

            # Execute the scheduled run (its finally handles semaphore release).
            # The condition detail rides the CALL (fire-scoped parameter —
            # never an instance attribute, which concurrent fires would
            # cross-contaminate); ``None`` for a schedule without a
            # condition keeps the row's ``error_message`` untouched.
            await self._execute_run(
                execution_id,
                "scheduled",
                semaphore_held=True,
                condition_detail=condition_detail,
            )
            semaphore_held = False  # _execute_run's finally releases it
            if self._fire_outcome == self.FIRE_OUTCOME_DIRECT:
                # A DELIVERED occurrence closes the non-delivery episode
                # (decisions.md DEC-9's cap block — the carrier clears on a
                # delivered occurrence, never on a rollover).
                await self._clear_episode()
            elif self._fire_outcome == self.FIRE_OUTCOME_FAILED:
                # A direct failure opens the non-delivery episode (the ONE
                # enumeration: defer · re-arm · direct-failure ·
                # taskless-enqueue).
                await self._open_episode()
        finally:
            if semaphore_held and self._execution_semaphore:
                self._execution_semaphore.release()
    
    def _manual_bypass_condition_detail(self) -> str | None:
        """The manual trigger's condition-BYPASS detail (fail-soft).

        A manual trigger BYPASSES the metric-condition gate — an operator
        asking NOW wins over a metric condition. The bypass is recorded
        TRUTHFULLY on the fire's own row: the detail carries
        ``decision: "fired"`` + ``bypassed: "manual"`` (plus the
        validation code when only a config error exists). Never raises:
        a detail-decoration failure degrades to ``None`` and the manual
        fire proceeds regardless.
        """
        if self._condition is None and self._condition_error is None:
            return None
        try:
            _sc = _schedule_condition_module()
            if self._condition is not None:
                return _sc.detail_json(_sc.bypass_detail(self._condition))
            return _sc.detail_json({
                "decision": "fired",
                "bypassed": "manual",
                "code": self._condition_error,
                "reason": "condition_validation_error",
            })
        except Exception as exc:  # noqa: BLE001 — decoration must never block a manual fire
            logger.warning(
                "Scheduler %s: manual-trigger condition bypass detail "
                "could not be built (%s: %s) — the bypassed fire proceeds "
                "without a condition detail",
                self.source_id,
                type(exc).__name__,
                exc,
            )
            return None

    async def _execute_trigger(self, execution_id: str) -> None:
        """Execute a manual trigger.
        
        Manual triggers ALWAYS use immediate execution (no job queue).
        This is a deliberate design for immediate user feedback.
        
        SCHEDULE METRIC CONDITIONS: a manual trigger BYPASSES the
        metric-condition gate (an operator asking NOW wins) — but the
        bypass is TRUTHFUL in the ledger: the fire's row carries the
        ``bypassed: "manual"`` detail (see
        ``_manual_bypass_condition_detail``).
        
        Args:
            execution_id: Unique ID for this execution
        """
        # Try to acquire semaphore with timeout
        if not await self._acquire_execution_slot(SCHEDULER_MANUAL_SEMAPHORE_TIMEOUT_S, execution_id):
            # Callback already called inside _acquire_execution_slot() on timeout
            return
        
        semaphore_held = True
        try:
            # Check if mapped instance is still active (for reuse_instance mode)
            if self._instance_mode == SchedulerInstanceMode.REUSE_INSTANCE:
                is_active, instance_id, instance_status = self._is_instance_active()
                # B28/B41 — a superseded MANUAL target is refused permanently
                # (same rule as the scheduled fire): no turn, no re-arm.
                if instance_id and self._instance_is_superseded(instance_id):
                    self._fire_outcome = self.FIRE_OUTCOME_REFUSED_PERMANENT
                    logger.warning(
                        "Scheduler %s: manual trigger %s REFUSED — the bound "
                        "instance %s is superseded (outcome=%s)",
                        self.source_id,
                        execution_id,
                        instance_id[:8],
                        self._fire_outcome,
                    )
                    if self._execution_callback:
                        try:
                            self._execution_callback(
                                execution_id=execution_id,
                                schedule_id=self.source_id,
                                status=ExecutionStatus.FAILED.value,
                                instance_id=instance_id,
                                error_message="superseded_target",
                            )
                        except Exception as e:
                            logger.warning(f"Execution callback error: {e}")
                    return
                if is_active and instance_id:
                    logger.info(
                        f"Skipping manual trigger {execution_id}: instance {instance_id} "
                        f"is still {instance_status} (reuse_instance mode)"
                    )
                    if self._execution_callback:
                        try:
                            self._execution_callback(
                                execution_id=execution_id,
                                schedule_id=self.source_id,
                                status=ExecutionStatus.SKIPPED.value,
                                instance_id=instance_id,
                                error_message=f"Instance still {instance_status}",
                            )
                        except Exception as e:
                            logger.warning(f"Execution callback error: {e}")
                    return  # finally still runs, releases semaphore
            
            # Execute the manual trigger (its finally handles semaphore
            # release). The manual fire BYPASSES the condition gate — an
            # operator asking NOW wins — and records the bypass truthfully
            # on its own row.
            await self._execute_run(
                execution_id,
                "manual",
                semaphore_held=True,
                condition_detail=self._manual_bypass_condition_detail(),
            )
            semaphore_held = False  # _execute_run's finally releases it
        finally:
            if semaphore_held and self._execution_semaphore:
                self._execution_semaphore.release()
