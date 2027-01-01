"""Shared scheduling service — the single seam behind agent tools AND REST.

This module is the CANONICAL HOME (phase-2, architecture §5) for the
create / cancel / get / list / update schedule flows. Phase-3 REST
handlers import these functions and the Pydantic models below verbatim;
the agent tools (``daemon/tools/scheduling.py``) call the same functions
through the factory closure. Neither surface duplicates the logic.

Pydantic-at-boundary (ADR-013 / architecture §2 OD-2)
-----------------------------------------------------
``create_schedule`` / ``update_schedule`` accept **either** a typed
``ScheduleCreatePayload`` / ``ScheduleUpdatePayload`` **or** a plain
``dict``. A dict is bridged via ``Model.model_validate(payload)`` at
function entry. Tools always pass a typed model; REST builds a typed
model too (so the bridge is bypassed); the dict-accept branch serves
tests and future internal callers. One validated contract downstream.

Cancel is terminal (ADR-005 / ADR-007)
--------------------------------------
``cancel_schedule`` is the SOLE writer of ``SourceStatus.CANCELLED``
(architecture §5.4 single-writer). It writes via the atomic
``cancel_source_config`` (one session: ``enabled=False`` +
``status='cancelled'``), preserves ``schedule_executions`` history, and
NEVER purges the history rows. Cancelled rows are hidden from the
default list and skipped by the boot filter (phase-1).

Concurrency model
-----------------
* **Per-source asyncio.Lock.** ``update_schedule`` and ``cancel_schedule``
  serialize on ONE shared per-source lock (keyed by ``source_id``, held
  across stop → mutate → start). This is the cancel-vs-cancel and
  cancel-vs-update race answer: both writers take the same lock, the
  cancelled-check runs INSIDE the lock on a freshly re-read row, and the
  atomic ``cancel_source_config`` write is therefore the deterministic
  last-write inside the critical section. ``create_schedule`` needs no
  lock (brand-new PK; duplicate-label check may still race two creates
  with the same label — accepted: table has no unique constraint on
  ``name``, second row wins the listing and the first keeps firing; both
  are visible and cancellable).
* **Lock lifetime.** Locks are created on demand and deliberately NEVER
  evicted: evicting a lock a waiter still references would split
  mutual exclusion (a third caller would build a fresh lock while the
  waiter drains the old one). Growth is O(number of schedules ever
  updated/cancelled) — a few hundred bytes each, bounded in practice by
  operator activity, never per-fire.
* **Evict-before-stop (architecture §5.2).** Both flows evict the
  registry entry BEFORE the graceful drain so concurrent trigger lookups
  cannot reach a draining adapter. Eviction uses the public
  ``SourceRegistry.unregister`` (pops the adapter, cancels the supervisor
  and autostart tasks synchronously), then the captured adapter
  reference is stopped directly — the registry's own ``stop_adapter``
  would no-op after eviction (it re-looks-up ``_adapters``) and its
  evict-at-the-end ordering re-opens the window §5.2 closes. The
  captured-reference pattern mirrors the one stop_adapter itself uses
  below its mid-function pop (``registry.py:686-696``).
* **Single-writer residual (architecture §5.4).** There is no version
  column on ``source_configs``; adapter status writes and service config
  writes remain last-write-wins. The per-source lock plus
  evict-before-stop shrinks the window to the adapter's own writers,
  which D4 already tolerates. Do NOT add a version column for this
  feature.

In-flight-job residual (architecture §5.3)
------------------------------------------
A trigger that already enqueued its JobItem is OUTSIDE the cancel
surface — ``cancel_schedule`` cannot recall it, and the job runs to
completion for a now-cancelled schedule. ``cancel_schedule`` therefore
echoes ``last_execution_id`` (latest row from ``schedule_executions`` by
``triggered_at``) so the operator can cancel the in-flight JobItem
directly. A cancel racing a due fire may still produce one final
execution; its ``triggered`` history row is correct and preserved.Adapter-rebuild seam (architecture §5.1)
----------------------------------------
PUT ``/schedules/{id}`` today is DB-only (no adapter rebuild) — a
pre-existing latent defect. THIS service is the adapter-rebuild seam:
stop → mutate → create_adapter_from_config → register → start. The
rebuild is NEW logic, not a reuse. Documented rebuild gap: a fire that
lands inside the <1s stop→start window is missed and acceptable (the
user explicitly asked for the change); history shows the truth.

Non-goal (mandatory): this service NEVER dispatches — it never mints
JobItems and never touches the HTTP job-creation endpoint or the
manager's message-enqueue path. It creates and mutates schedule rows;
the SchedulerAdapter fires them.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone as _stdlib_timezone
from typing import Any
from zoneinfo import ZoneInfo

from croniter import croniter
from croniter import CroniterBadCronError
from pydantic import BaseModel, Field

from daemon.constants import SOURCE_CONFIG_PAGE_SIZE

logger = logging.getLogger(__name__)

# The source_configs.source_type value every scheduler row carries. The
# service refuses to touch rows of any other type (chat sources are not
# schedules).
SCHEDULER_SOURCE_TYPE = "scheduler"

# Audit-only sentinel passed as ``caller_instance_id`` by the REST create
# route (it has no calling instance). Creator capture SUPPRESSES it — a
# REST-created schedule must never persist a ``creator_instance_id`` key.
# Import this in the router instead of re-typing the literal so a rename
# there cannot silently re-enable REST creator capture (the B1 defect class).
REST_CALLER_ID = "rest-api"

# Human-facing recurrence keys stored in config_json. The adapter itself
# keys off run_at / schedule / interval_seconds; the recurrence key is a
# human-intent echo so list/get surfaces can say "daily 06:30 UTC" without
# re-deriving intent from raw cron.
_RECURRENCE_ONCE = "once"
_RECURRENCE_DAILY = "daily"
_RECURRENCE_WEEKLY = "weekly"
_RECURRENCE_CRON = "cron"
_RECURRENCES = (_RECURRENCE_ONCE, _RECURRENCE_DAILY, _RECURRENCE_WEEKLY, _RECURRENCE_CRON)

_VALID_INSTANCE_MODES = ("new_instance", "reuse_instance")

# ---------------------------------------------------------------------------
# SYSTEM-OWNED SCHEDULE PROTECTION (A1 chokepoint delegation)
# ---------------------------------------------------------------------------
# The CLASSIFICATION + TYPED REFUSAL live in the generic chokepoint
# ``daemon.services.schedule_row_class`` (owner class "system" iff
# ``system_owned is True`` OR ``config["system_key"]`` is non-null; a
# closed-vocabulary reason code per refused verb family).  THIS module is
# the SERVICE layer where every mutating verb re-asserts the guard, so
# tools + REST routers inherit it; they only MAP the typed exception
# (HTTP 403 / house error echo carrying the code).
#
# The single explicit operator override is the daemon env
# ``ENSEMBLE_SYSTEM_OWNED_WRITE_OVERRIDE``, read PER CALL from the process
# environment by the host operator; not reachable from any agent tool.  It
# is deliberately NOT a request parameter — a request-shaped flag would be
# reachable by any caller with bash access to the API.
from daemon.services.schedule_row_class import (  # noqa: E402,F401  (import block)
    CODE_RUN_NOW_CONFIG_DEGRADED,
    CODE_RUN_NOW_FENCE_REFUSED,
    CODE_RUN_NOW_NOT_AUTHORISED,
    CODE_RUN_NOW_NOT_PERMITTED,
    CODE_RUN_NOW_UNAVAILABLE,
    OWNER_AGENT,
    OWNER_SYSTEM,
    SYSTEM_OWNED_WRITE_OVERRIDE_ENV,
    VERB_CANCEL,
    VERB_CONFIG_REPLACE,
    VERB_CONDITION_EDIT,
    VERB_PAUSE,
    VERB_RESUME,
    VERB_RUN_NOW,
    VERB_START,
    VERB_STOP,
    VERB_UPDATE,
    SystemOwnedScheduleError,
    SystemScheduleRefused,
    assert_not_creating_system_row,
    assert_row_mutable,
    is_system_owned_flag,
    is_system_row,
    owner_class,
    run_now_refusal_code,
    system_key_of,
    system_owned_write_override_enabled,
)

#: operation string -> verb family.  The legacy ``operation=`` argument the
#: original C2 guard used is preserved (pinned by the write-guard tests and
#: by the router comments that name it), while the VERB decides the typed
#: reason code.  An unknown operation falls back to ``update``.
_OPERATION_VERB_MAP: dict[str, str] = {
    "cancel": VERB_CANCEL,
    "update": VERB_UPDATE,
    "rest-put-config-merge": VERB_CONFIG_REPLACE,
    "rest-stop": VERB_STOP,
    "rest-start": VERB_START,
}


# ---------------------------------------------------------------------------
# THE CONDITION TIER (R1) — the receipt must NAME the tier the write landed
# in, because a condition has TWO homes and they behave differently:
#
#   * an AGENT-OWNED row (NO ``system_key``) — the condition lives in the
#     ROW (the DB tier: ``source_configs.config`` jsonb at
#     ``config->'condition'``).  The boot seeder never adopts the row (no
#     system key => ``find_system_row`` does not match it), so a
#     tool-written condition is DURABLE across a boot cycle.
#   * a SYSTEM-OWNED row (a ``system_key`` is present) — the condition is
#     DERIVED from the CODE-CONSTANT spec tier
#     (``daemon/services/system_schedules/registry.py`` -> the member's
#     ``expected_config()``).  The boot seeder detects a divergent stored
#     value and REPAIRS it back to the constant at EVERY boot, so a write
#     there is silently erased — which is why the write is REFUSED.
#
# The statement is emitted by the SURFACES that own the condition channel
# (the agent tool and the REST route).  It is deliberately NOT added to
# ``daemon/services/schedule_row_class.py``: that module's refusal message
# is shared by EVERY verb family and existing pins assert its text.
# ---------------------------------------------------------------------------

#: The tier statement for a condition written on an AGENT-OWNED row.
CONDITION_TIER_AGENT_ROW = "row — DB-authoritative, agent-owned"

#: The tier statement for a condition on a SYSTEM-OWNED row (the refusal
#: side): the condition is not stored truth there, it is derived.  The
#: statement the surfaces EMIT is :func:`condition_tier_note` (which also
#: NAMES THE CODE OWNER); this constant is the owner-less base text.
CONDITION_TIER_SYSTEM_SPEC = (
    "condition is derived — the registry spec owns it; the boot seeder "
    "repairs this value"
)


def _rearm_timestamp() -> str:
    """The ISO-8601 UTC timestamp OF A RE-ARM.

    The moment the adapter was rebuilt and started with the new config —
    NOT the moment the request arrived.  It is the receipt's "last re-armed
    at <ts>" and it is stamped ONLY when a re-arm actually happened (a
    paused row, a failed rebuild and a request that carried no condition
    leave it ``None``).
    """
    return datetime.now(_stdlib_timezone.utc).isoformat()


def condition_code_owner(system_key: str | None) -> str:
    """The CODE OWNER of a row's condition — the registry MEMBER whose spec
    tier owns the stored value.

    READ-ONLY against ``daemon/services/system_schedules/registry.py`` (that
    module belongs to ANOTHER lane — this cut only IMPORTS it).  The
    resolution FAILS SOFT: if the registry cannot be imported/read, or the
    key is not a member, the ``system_key`` ITSELF is named — never a bare
    "cannot".  A refusal that says "somebody else owns this" without naming
    whom is not an answer an operator can act on.
    """
    if not system_key:
        return "the owning code owner is unknown (the row carries no system_key)"
    try:
        from daemon.services.system_schedules import registry as _registry

        definition = _registry.get_definition(system_key)
    except Exception as exc:  # noqa: BLE001 — fail SOFT, name the key
        logger.warning(
            "scheduling_service: the system-schedule registry could not be "
            "read (%s) — naming the system_key instead",
            type(exc).__name__,
        )
        return (
            f"the registry spec member {system_key!r} (the registry could "
            f"not be read: {type(exc).__name__})"
        )
    if definition is None:
        return f"the registry spec member {system_key!r}"
    return (
        f"the registry spec member {definition.key!r} "
        f"(owner: {definition.owner})"
    )


def condition_tier_note(owner: str, *, system_key: str | None = None) -> str:
    """The ONE tier statement for a condition write on a row of ``owner``.

    ``owner`` is the row-class vocabulary value (``"agent"`` / ``"system"``)
    — ``schedule_row_class.owner_class(row)``.  ``system_key`` names the
    CODE OWNER on a system row (the registry member whose spec tier owns the
    value) — see :func:`condition_code_owner`.

    One derivation point, so the agent tool and the REST route can never
    disagree about the tier.
    """
    if owner != OWNER_SYSTEM:
        return CONDITION_TIER_AGENT_ROW
    return (
        "condition is derived — the registry spec owns it "
        f"({condition_code_owner(system_key)}); the boot seeder repairs "
        "this value"
    )


# ---------------------------------------------------------------------------
# THE RE-ARM OUTCOME (R2) — the receipt must tell the operator whether the
# RUNNING GATE now holds the new condition.
#
# ``SchedulerAdapter`` parses the ``condition`` block ONCE at CONSTRUCTION
# (``daemon/sources/adapters/scheduler.py``) and never re-reads it at fire
# time — so "the row was written" and "the running adapter enforces the new
# condition" are DIFFERENT facts.  The receipt reports the SECOND one, and
# it reports it HONESTLY: four states, never one boolean that silently
# lies.
# ---------------------------------------------------------------------------

#: The adapter was rebuilt from the new config AND started — the running
#: gate now holds the new condition.
REARM_REBUILT_AND_STARTED = "rebuilt_and_started"

#: The row is PAUSED (not enabled): the service deliberately does NOT
#: re-arm a paused row — there is no running gate to update.
REARM_NOT_REARMED_PAUSED = "not_rearmed_paused"

#: The re-arm did NOT happen (the adapter could not be evicted / rebuilt /
#: started).  The row persists and the schedule starts on the next boot.
REARM_FAILED = "rearm_failed"

#: No re-arm was attempted (the request carried no condition).
REARM_NOT_APPLICABLE = "not_applicable"


def _is_system_owned(row: object) -> bool:
    """Legacy strict-flag helper (kept for the pinned write-guard tests).

    STRICT ``is True`` on the PROTECTION COLUMN only — a test-double's
    truthy attribute is not the flag.  The full row-class classifier
    (flag OR ``config["system_key"]``) is
    ``schedule_row_class.is_system_row``; every mutating surface uses
    :func:`assert_system_owned_writable`, which consults the classifier.
    """
    return is_system_owned_flag(row)


def assert_system_owned_writable(
    row: object,
    *,
    operation: str,
    verb: str | None = None,
) -> None:
    """REFUSE a write to a system-owned schedule (the service chokepoint).

    Called by EVERY mutating service entry (update / cancel) and by the
    REST routes that write a schedule row directly (PUT config-merge,
    POST /stop, POST /start, sources PUT).  Delegates to the generic
    chokepoint so the refusal is TYPED (``SystemScheduleRefused``, a
    ``SystemOwnedScheduleError`` — both a ``ValueError``), carrying the
    verb family's closed-vocabulary reason code.  The ``operation`` string
    is echoed verbatim in the message (legacy shape preserved).
    """
    resolved_verb = verb or _OPERATION_VERB_MAP.get(operation, VERB_UPDATE)
    assert_row_mutable(row, verb=resolved_verb, operation=operation)


def _update_verb(payload: "ScheduleUpdatePayload") -> str:
    """The verb family an update payload expresses.

    ``condition-edit`` is its OWN family whenever the payload CARRIES a
    condition — INCLUDING an EXPLICIT CLEAR (an explicit null).  The
    distinction is made on ``model_fields_set`` (pydantic v2), NEVER on the
    VALUE: an omitted condition and an explicit null are BOTH ``None`` as
    values, and only the fields-set tells them apart.

    WHY the family matters: ``update_schedule`` fences the write with
    ``assert_system_owned_writable(row, operation=_verb, verb=_verb)``.  A
    condition edit that was fenced as the LOOSER ``update`` family would
    answer ``SYSTEM_SCHEDULE_UPDATE`` where the REST path answers
    ``SYSTEM_SCHEDULE_CONDITION_EDIT`` — the agent tool would become a
    hole around the REST fence (the "a pin that only matches a new string
    silently guts the guard" family of defect).

    ``pause`` / ``resume`` are their OWN families when the payload ONLY
    toggles ``paused``; a payload that also touches another field is the
    broader ``update`` family (the dominant mutation).
    """
    # A condition in the payload (set OR explicitly cleared) is the
    # condition-edit family — the same derivation the REST route makes
    # (``daemon/routers/schedules.py``: an incoming ``condition`` key ⇒
    # VERB_CONDITION_EDIT).
    if "condition" in payload.model_fields_set:
        return VERB_CONDITION_EDIT
    touched = [
        value
        for value in (
            payload.label,
            payload.message,
            payload.when,
            payload.timezone,
            payload.priority,
        )
        if value is not None
    ]
    if not touched and payload.paused is True:
        return VERB_PAUSE
    if not touched and payload.paused is False:
        return VERB_RESUME
    return VERB_UPDATE



# ---------------------------------------------------------------------------
# Payload / response models (canonical home — phase-3 imports these)
# ---------------------------------------------------------------------------


class ScheduleCreatePayload(BaseModel):
    """Create-side contract. CANONICAL field names (architecture §5):

    ``timezone`` (not ``tz``), ``cron_expression`` (not ``raw_cron``),
    ``weekday`` is 0=Sun..6=Sat (matches cron DOW). Phase-3 REST may
    surface Mon-Sun for UI convention but maps at its boundary.
    """

    label: str = Field(..., min_length=1, max_length=128)
    agent: str = Field(..., description="Agent ID to invoke")
    message: str = Field(..., min_length=1)
    when: str = Field(
        ...,
        description=(
            "User-stated local time: ISO 8601 (naive or tz-aware) for "
            "recurrence=once, HH:MM for daily/weekly. Unused for cron."
        ),
    )
    timezone: str | None = Field(
        default=None,
        description=(
            "IANA timezone (e.g. 'America/New_York'); None = the user "
            "timezone setting (when set), then "
            "SchedulingConfig.default_timezone, then host-local, then UTC "
            "with a loud warning echoed in the response."
        ),
    )
    recurrence: str = Field(..., description="once | daily | weekly | cron")
    weekday: int | None = Field(
        default=None,
        ge=0,
        le=6,
        description="0=Sun..6=Sat for recurrence=weekly (canonical, matches cron DOW)",
    )
    cron_expression: str | None = Field(
        default=None,
        description="Raw cron expression. Required when recurrence=cron.",
    )
    project_id: str | None = None
    priority: int = Field(default=5, ge=1, le=10)
    instance_mode: str = Field(
        default="new_instance",
        description="new_instance (default) | reuse_instance",
    )
    condition: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional fire condition block (sched-metric-rest); validated at "
            "write time in the service; omitted from config when None."
        ),
    )


class ScheduleCreateResponse(BaseModel):
    source_id: str
    label: str
    status: str
    next_run_at_local: str | None  # ISO in the schedule's timezone
    next_run_at_utc: str | None  # ISO in UTC
    tz_warning: str = ""  # non-empty when the tz chain fell back


class ScheduleCancelResponse(BaseModel):
    source_id: str
    status: str  # "cancelled"
    cancelled_at: str  # ISO UTC
    last_execution_id: str | None = None  # §5.3 echo — cancel the in-flight JobItem with this


class ScheduleWindow(BaseModel):
    """The scheduling WINDOW of a windowed (chain-mode) schedule.

    READ-side echo of the window ALREADY stored in the row's ``chain``
    block (``chain.window_start`` / ``window_end`` / ``weekday`` /
    ``timezone``) — there is NO migration and NO write path for it: the
    stored shape is the source of truth and this model only names it.

    ``None`` on every row without a window.
    """

    start: str | None = None  # HH:MM — window start
    end: str | None = None  # HH:MM — window end
    weekday: int | None = None  # 0=Sun..6=Sat (canonical)
    timezone: str | None = None  # IANA name


class ScheduleDetail(BaseModel):
    source_id: str
    label: str
    status: str
    recurrence: str | None  # once | daily | weekly | cron | "weekly (windowed)"
    local_time: str | None  # HH:MM for daily/weekly; full user-stated ISO for once
    timezone: str | None  # IANA name (resolved, as stored)
    weekday: int | None  # 0=Sun..6=Sat (canonical)
    cron_expression: str | None  # raw cron for recurrence="cron"
    instance_mode: str | None
    next_run_at_local: str | None
    next_run_at_utc: str | None
    agent: str | None  # = REST `agent_id`
    project_id: str | None
    last_run_at: str | None
    cancelled_at: str | None = None  # populated when status == "cancelled"
    tz_warning: str = ""
    # ── Deferral visibility (commission ``scheduler-deferred-alarm-delivery``
    # · decisions.md DEC-12 / plan §(c) C4) ──────────────────────────────
    #: The number of occurrences coalesced into the CURRENT deferral
    #: generation (``config['_defer_count']``).  It resets to 0 on the next
    #: DIRECT dispatch — so ``deferred`` + ``deferred_count == 0`` is the
    #: NORMAL post-delivery shape and must NOT be read as "a deferral is
    #: pending" (the authoritative pending-delivery indicator is the
    #: generation marker, not this field).
    deferred_count: int = 0
    #: The status of the LAST fire (``get_latest_execution(...).status``) —
    #: NOT the delivery's fate.  ``triggered`` is the named TELL for a
    #: crash between the start row and the complete row; ``deferred`` /
    #: ``failed`` / ``completed`` are closed states.
    last_execution_status: str | None = None
    #: The scheduling WINDOW (start / end / weekday / timezone) — echoed
    #: from the stored ``chain`` block.  ``None`` for every row that has
    #: no window (the common case).
    window: ScheduleWindow | None = None
    #: Raw ``enabled`` column — the operator's pause flag.  ``False``
    #: means the row is paused (enabled=False + status='stopped').
    enabled: bool = True
    #: Derived armed flag: ``enabled`` is True AND ``status`` not in
    #: {cancelled, stopped}.  A disarmed row renders NO next-fire.
    armed: bool = True
    #: Optional fire condition echoed from the stored config
    #: (sched-metric-rest).  ``None`` when the row carries none.
    condition: dict[str, Any] | None = None
    #: PROTECTION FLAG (disk-watchdog commission, 2026-12-13): the row is
    #: SYSTEM-OWNED — agent cancel is refused with a loud Emperor-named
    #: error, and the supersede release skips it.  Echoed so a caller can
    #: SEE why a cancel would be refused before attempting it.
    system_owned: bool = False
    #: The OWNER CLASS (A3, generic system-schedule-row-class): ``"system"``
    #: when the row is daemon-owned (``system_owned`` OR a non-null
    #: ``config["system_key"]``), else ``"agent"``.  The single marker every
    #: read surface renders so an operator can tell the two classes apart.
    owner: str = "agent"
    #: The stable SYSTEM IDENTITY (``config["system_key"]``) — ``None`` for
    #: every agent-owned row.  Never the human label (a rename cannot move
    #: the identity).
    system_key: str | None = None
    #: A one-line, human-readable CONDITION SUMMARY (A3) derived from the
    #: stored ``config["condition"]`` block — e.g.
    #: ``"metric ensemble_disk_watchdog_sustained_breach gte 1
    #: (on_no_data=closed)"``.  ``None`` when the row carries no condition.
    condition_summary: str | None = None
    #: The stored JOB PRIORITY (the ``config["priority"]`` key the write
    #: path stores) — ``None`` when the row carries none (the create side
    #: omits the default, so "absent" and "5" are different stored truths).
    #: Before this field existed the write path could set a priority the
    #: projection could NEVER show — a write nobody could verify.
    priority: int | None = None
    #: IS THIS ROW'S CONDITION OWNED BY CODE?  ``True`` when the row is
    #: SYSTEM-OWNED (``config["system_key"]`` present) AND carries a
    #: condition: the stored condition is a PROJECTION OF A PYTHON LITERAL
    #: (the registry spec), and the boot seeder REPAIRS it back to that
    #: literal at every boot — so the row's condition is NOT the gate's
    #: condition and the operator must not read it as theirs.  The WRITE
    #: path for such a row is refused (``SYSTEM_SCHEDULE_CONDITION_EDIT``);
    #: this field closes the READ side.  An agent-owned row renders
    #: normally (``False``).
    condition_code_owned: bool = False
    #: THE CODE OWNER of this row's condition — the registry MEMBER whose
    #: spec tier owns it (e.g. ``the registry spec member
    #: 'disk_watchdog_backstop_v1' (owner: daemon.services.disk_watchdog)``).
    #: ``None`` for an agent-owned row (or a system row with no condition).
    #: The resolution FAILS SOFT: an unreadable registry names the
    #: ``system_key`` itself, never a bare "cannot".
    condition_code_owner: str | None = None


class ScheduleListItem(ScheduleDetail):
    """Same shape as ScheduleDetail; list surfaces it directly."""


class ScheduleUpdatePayload(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=128)
    message: str | None = None
    when: str | None = None
    timezone: str | None = None
    paused: bool | None = None
    priority: int | None = Field(default=None, ge=1, le=10)
    instance_mode: str | None = Field(
        default=None,
        description=(
            "new_instance | reuse_instance. Omitted = leave the stored "
            "value untouched. Set to reuse_instance to bind an existing "
            "row to the caller's instance (the self_alarm re-arm path)."
        ),
    )
    condition: dict[str, Any] | None = Field(
        default=None,
        description=(
            "The fire-CONDITION block (the metric-condition language of "
            "daemon.services.schedule_condition). THREE states, told apart "
            "by model_fields_set (pydantic v2) — NEVER by the value: "
            "OMITTED (the field is not in model_fields_set) = LEAVE the "
            "stored condition UNCHANGED (a live gate is never nulled out "
            "by an unrelated edit); EXPLICIT NULL = CLEAR the stored "
            "condition (the config key is REMOVED); a MAPPING = REPLACE "
            "the stored condition. Shape-validated at the write boundary "
            "through the ONE validator (_validate_condition_shape)."
        ),
    )


class ScheduleUpdateResponse(BaseModel):
    source_id: str
    label: str
    status: str
    paused: bool
    next_run_at_local: str | None
    next_run_at_utc: str | None
    tz_warning: str = ""
    enabled: bool = True
    armed: bool = True
    #: The POST-WRITE fire condition (echo of the stored block) — ``None``
    #: when the row carries none.  READ-BACK: the update echo proves the
    #: write landed (the write tier == the read tier — the DB).
    condition: dict[str, Any] | None = None
    #: The POST-WRITE one-line condition summary (the same projection the
    #: list/detail surfaces carry).
    condition_summary: str | None = None
    #: The OWNER CLASS of the written row (``"agent"`` / ``"system"``) —
    #: the fact the tier statement is DERIVED from.
    owner: str = OWNER_AGENT
    #: The row's SYSTEM IDENTITY (``config["system_key"]``) — ``None`` for
    #: an agent-owned row.  It is the INPUT to the code-owner resolution
    #: (the registry member whose spec tier owns the condition).
    system_key: str | None = None
    #: THE RE-ARM OUTCOME (R2): did the RUNNING adapter pick the new
    #: condition up?  One of ``rebuilt_and_started`` / ``not_rearmed_paused``
    #: / ``rearm_failed`` / ``not_applicable``.  NEVER a bare boolean: "the row was written" and
    #: "the running gate enforces the new condition" are different facts.
    rearm_status: str = REARM_REBUILT_AND_STARTED
    #: A one-line human note for ``rearm_status``.
    rearm_detail: str | None = None
    #: "last re-armed at <ts>" — the ISO-8601 UTC timestamp OF THE RE-ARM
    #: (the moment the adapter was rebuilt and started with the new
    #: condition) — NOT the time of the request.  It is ``None`` when NO
    #: re-arm happened (a paused row, a failed rebuild, a request that
    #: carried no condition): a "last re-armed" that implies a re-arm that
    #: did not occur is exactly the phantom this field must not be.
    #: It is deliberately NOT persisted into ``source_configs.config``: on a
    #: system row that key is not in the registry's drift contract, so the
    #: boot seeder would treat it as DRIFT and REPAIR IT AWAY.
    last_rearmed_at: str | None = None


# ---------------------------------------------------------------------------
# Dependency wiring — configured by InstanceManager.scheduling_service
# (lazy property mount); phase-3 REST reaches the same configured module.
# ---------------------------------------------------------------------------


class _Deps:
    """Service dependencies. ``None`` until ``configure()`` runs."""

    def __init__(self) -> None:
        self.source_repo: Any = None
        self.source_registry: Any = None
        self.project_repository: Any = None


# Single-manager assumption (intentional, do NOT restructure): this
# module-level ``_deps`` singleton assumes exactly ONE ``InstanceManager``
# mounts the scheduling service per the standard production deploy shape
# (one daemon = one manager). Multi-manager per process is not supported
# here and would require per-manager dep threading (out of scope; future
# refactor only if multi-manager per process becomes a real deploy shape).
_deps = _Deps()

# Per-source serialization (see module docstring "Concurrency model").
_source_locks: dict[str, asyncio.Lock] = {}
_locks_guard = asyncio.Lock()


async def _get_source_lock(source_id: str) -> asyncio.Lock:
    """Return the per-source lock, creating it on first use (never evicted)."""
    async with _locks_guard:
        lock = _source_locks.get(source_id)
        if lock is None:
            lock = asyncio.Lock()
            _source_locks[source_id] = lock
        return lock


def configure(
    source_repo: Any = None,
    source_registry: Any = None,
    project_repository: Any = None,
) -> None:
    """Wire the repository / registry dependencies (idempotent).

    Called by ``InstanceManager.scheduling_service`` on first access and
    safe to call again with richer deps. Passing ``None`` leaves the
    existing value untouched so partial test doubles do not clobber a
    previously-configured dep. ``project_repository`` backs the user
    timezone preference rung of the tz resolution chain (best-effort —
    the chain falls through silently when it is absent).
    """
    if source_repo is not None:
        _deps.source_repo = source_repo
    if source_registry is not None:
        _deps.source_registry = source_registry
    if project_repository is not None:
        _deps.project_repository = project_repository


def _require_repo() -> Any:
    if _deps.source_repo is None:
        raise RuntimeError(
            "scheduling_service is not configured: source_repo missing "
            "(mount via InstanceManager.scheduling_service first)"
        )
    return _deps.source_repo


def _require_registry() -> Any:
    if _deps.source_registry is None:
        raise RuntimeError(
            "scheduling_service is not configured: source_registry missing "
            "(mount via InstanceManager.scheduling_service first)"
        )
    return _deps.source_registry


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _default_scheduling_timezone() -> str | None:
    """Best-effort read of SchedulingConfig.default_timezone (None on boot-order gaps)."""
    try:
        from daemon.config import SchedulingConfig

        return SchedulingConfig().default_timezone
    except Exception as exc:  # noqa: BLE001 — bootstrap-safety (mirrors adapter)
        logger.debug("scheduling_service: SchedulingConfig unavailable (%s)", exc)
        return None


def _zone_name(zone: Any) -> str:
    """IANA name for a resolved zone; ``datetime.timezone.utc`` renders as 'UTC'."""
    if isinstance(zone, ZoneInfo):
        return str(zone)
    return "UTC"


def _parse_hhmm(when: str) -> tuple[int, int]:
    """Parse 'HH:MM' (or 'HH:MM:SS') into (hour, minute). Raises ValueError."""
    text = when.strip()
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return parsed.hour, parsed.minute
    raise ValueError(
        f"Invalid when '{when}' for a recurring schedule: expected HH:MM (local wall-clock)"
    )


async def _user_timezone_setting() -> str | None:
    """Read the user timezone preference off the configured project repo.

    Best-effort bootstrap-safety (mirrors ``_default_scheduling_timezone``):
    ``None`` — never a raise — whenever the repo is unconfigured or the
    read fails. The underlying helper already treats unset / invalid-at-
    read rows as ``None`` (fall through the chain silently).
    """
    project_repo = _deps.project_repository
    if project_repo is None:
        return None
    from daemon.services.user_timezone_utils import get_user_timezone_preference

    try:
        return await asyncio.to_thread(get_user_timezone_preference, project_repo)
    except Exception as exc:  # noqa: BLE001 — bootstrap-safety (mirrors adapter)
        logger.debug("scheduling_service: user tz preference unavailable (%s)", exc)
        return None


async def _resolve_schedule_timezone(payload_tz: str | None) -> tuple[Any, str, str]:
    """Resolve the payload timezone through the D2 chain (user-setting aware).

    Chain (ordered): explicit ``payload_tz`` → user timezone setting
    (``project_metadata_records`` singleton, when set + valid) →
    ``SchedulingConfig.default_timezone`` (env) → host-local → UTC + loud
    warning. The resolver itself (``daemon.util.tz.resolve_timezone``)
    stays pure — the user-setting rung is fed in as the preferred
    ``default`` here at the service-wrapper layer, where repo access lives.

    Semantics: an explicit param ALWAYS wins (and skips the metadata read);
    a SET + VALID user tz beats the env default and resolves cleanly (no
    warning — deliberate user choice); an unset / invalid stored value
    falls through SILENTLY to the env rung; the UTC terminal warning is
    unchanged.

    Returns ``(zone, zone_name, tz_warning)``. The warning is NEVER
    suppressed (OD-4) — callers echo it into every response surface.
    """
    from daemon.util.tz import resolve_timezone

    default = _default_scheduling_timezone()
    if not payload_tz:
        # Only spend the metadata read when the explicit param is absent
        # (one read per create/update, zero when the caller pinned a tz).
        user_tz = await _user_timezone_setting()
        if user_tz:
            default = user_tz
    zone, warning = resolve_timezone(
        payload_tz,
        default=default,
        for_tool=True,
    )
    return zone, _zone_name(zone), (warning or "")


def _build_config_json(
    *,
    payload: ScheduleCreatePayload,
    zone_name: str,
    run_at_iso: str | None,
    cron_expression: str | None,
    local_time: str,
) -> dict[str, Any]:
    """Build the ``source_configs.config`` dict for one schedule row.

    The adapter reads: run_at / schedule / timezone / agent / message /
    project_id / priority / instance_mode. The recurrence / local_time /
    timezone keys are human-intent echoes for the list/get surfaces.
    """
    config: dict[str, Any] = {
        "agent": payload.agent,
        "message": payload.message,
        "timezone": zone_name,
        "recurrence": payload.recurrence,
        "local_time": local_time,
    }
    if payload.project_id:
        config["project_id"] = payload.project_id
    if payload.priority != 5:
        config["priority"] = payload.priority
    # One-time schedules are forced to new_instance by the adapter anyway;
    # store the requested value so the echo is honest.
    config["instance_mode"] = payload.instance_mode
    if payload.condition is not None:
        config["condition"] = payload.condition
    if run_at_iso is not None:
        config["run_at"] = run_at_iso
    if cron_expression is not None:
        config["schedule"] = cron_expression
    return config


def _compute_next_run(config: dict[str, Any]) -> tuple[str | None, str | None, str]:
    """Compute (next_run_local_iso, next_run_utc_iso, tz_warning) for a config dict.

    Mirrors ``SchedulerAdapter._get_next_trigger_time`` semantics:
    ``once`` → stored run_at (None once past); recurring → croniter from
    now in the stored timezone. Returns (None, None, "") when the
    timezone is unresolvable or the schedule has no next occurrence.
    """
    tz_name = config.get("timezone")
    run_at_raw = config.get("run_at")
    cron_expr = config.get("schedule")
    try:
        zone = ZoneInfo(tz_name) if tz_name else None
    except Exception:  # noqa: BLE001 — bad stored tz → no echo rather than raise
        zone = None
    if zone is None:
        return None, None, ""

    now = datetime.now(zone)
    next_dt: datetime | None = None
    if run_at_raw:
        try:
            run_at = datetime.fromisoformat(str(run_at_raw).replace("Z", "+00:00"))
        except ValueError:
            return None, None, ""
        if run_at.tzinfo is None:
            run_at = run_at.replace(tzinfo=zone)
        # Past-due one-shots are not "next" — the adapter either fires them
        # immediately (within the lateness cap) or skips them (D3); either
        # way the operator reads the truth from the executions history.
        if run_at > now:
            next_dt = run_at
    elif cron_expr:
        # F2 / D8 (DST fix, 2026-10-02): wrap croniter with the
        # canonical tz layer (re-anchoring + roundtrip phantom
        # detection + cron-expression-literal recovery). See
        # ``daemon.util.tz.compute_next_cron_fire`` for the
        # empirical croniter 6.0.0 trace; the cron path now
        # consistently picks the post-DST / later-occurrence
        # semantics so fires stay continuous in UTC across DST
        # (e.g. daily 06:00 NY on Nov 1 → 11:00Z EST).
        try:
            from daemon.util.tz import compute_next_cron_fire as _next_cron_fire
            cron_fire = _next_cron_fire(cron_expr, now, zone)
            if cron_fire is not None:
                next_dt = cron_fire
            else:
                try:
                    next_dt = croniter(cron_expr, now).get_next(datetime)
                except (CroniterBadCronError, ValueError):
                    return None, None, ""
        except (CroniterBadCronError, ValueError):
            return None, None, ""

    if next_dt is None:
        return None, None, ""
    local_iso = next_dt.isoformat()
    utc_iso = next_dt.astimezone(_stdlib_timezone.utc).isoformat()
    return local_iso, utc_iso, ""


def compute_next_run(config: dict[str, Any]) -> tuple[str | None, str | None, str]:
    """PUBLIC — the stored-config next-fire computation (ONE source).

    EVERY surface (tool list, REST list, REST GET, REST PUT, and the
    tool-update echo) reads its next-fire from THIS function, which
    computes it from the STORED config.  The stored config is the only
    source: there is NO adapter-derived path (M-D deleted it), so no
    sentinel (e.g. "__PAST_LATENESS_CAP__") can reach a response.
    """
    return _compute_next_run(config)


#: The EFFECTIVE recurrence label rendered for a chain-mode (windowed)
#: row.  A chain row STORES ``recurrence="once"`` (its ``run_at`` is
#: rewritten at each fire by the adapter's re-arm), so echoing the
#: stored value told the operator "once" about a self-rescheduling
#: weekly task.  The derivation is READ-SIDE ONLY — the stored value is
#: never rewritten and no row is migrated.
DERIVED_CHAIN_RECURRENCE = "weekly (windowed)"

#: A CANCELLED row is TERMINAL: it keeps its name (history) and its
#: execution history, but it no longer OWNS its label — a live row may
#: reuse it.
_STATUS_CANCELLED = "cancelled"


def _chain_block(config: Any) -> dict[str, Any] | None:
    """Return the row's ``chain`` block (the windowed-chain marker).

    ``None`` for a missing / empty / non-dict ``chain`` — the same rule
    the scheduler adapter applies when it decides whether a row is a
    chain row (``daemon/sources/adapters/scheduler.py``).
    """
    if not isinstance(config, dict):
        return None
    chain = config.get("chain")
    if isinstance(chain, dict) and chain:
        return chain
    return None


def _derive_window(config: Any) -> ScheduleWindow | None:
    """Derive the scheduling WINDOW from the stored chain block.

    ``None`` when the row carries no chain block (the common case).
    """
    chain = _chain_block(config)
    if chain is None:
        return None
    weekday = chain.get("weekday")
    try:
        weekday_int = int(weekday) if weekday is not None else None
    except (TypeError, ValueError):
        weekday_int = None
    return ScheduleWindow(
        start=chain.get("window_start"),
        end=chain.get("window_end"),
        weekday=weekday_int,
        timezone=chain.get("timezone"),
    )


def listing_view(config: Any) -> dict[str, Any]:
    """PUBLIC — the truth-telling listing view of a STORED config.

    Returns ``{"recurrence": ..., "window": {...} | None, "project_id":
    ...}``:

    * ``recurrence`` — the EFFECTIVE recurrence.  For a windowed
      (chain-mode) row this is the DERIVED label, NEVER the stored
      "once" (the stored value is echoed only for rows without a
      window);
    * ``window`` — the window echo (start / end / weekday / timezone),
      ``None`` for every row without a window;
    * ``project_id`` — the row's project scope.

    BOTH listing surfaces (the agent tool list and the REST list) derive
    their values through THIS function, so the two surfaces can never
    disagree about the same row.
    """
    config = config if isinstance(config, dict) else {}
    chain = _chain_block(config)
    recurrence = (
        DERIVED_CHAIN_RECURRENCE if chain is not None else config.get("recurrence")
    )
    window = _derive_window(config)
    return {
        "recurrence": recurrence,
        "window": window.model_dump() if window is not None else None,
        "project_id": config.get("project_id"),
    }


def _scheduler_row_or_none(config: Any) -> Any:
    """Return the row when it exists and is a scheduler row, else None."""
    if config is None:
        return None
    if getattr(config, "source_type", None) != SCHEDULER_SOURCE_TYPE:
        return None
    return config


class LabelNamespaceUnavailable(Exception):
    """Raised when the label-namespace scan cannot be completed.

    The scan is FAIL-CLOSED: an unavailable repository (or any error
    during the paged scan) must NOT be answered as "no conflict".  This
    exception propagates from ``_rows_named`` through ``live_label_conflict``
    and ``resolve_label_row``; callers refuse the operation (REST → 503
    ``SCHEDULE_LABEL_CHECK_UNAVAILABLE``; the tool surface surfaces its
    usual ``ERROR: ...`` string).
    """


def is_armed(enabled: Any, status: Any) -> bool:
    """ARMED = ``enabled`` is True AND ``status`` not in {cancelled, stopped}.

    The status is compared BY VALUE (``getattr(status, "value", status)``),
    never by ``str(status)``: a ``SourceStatus`` enum member stringifies to
    ``"SourceStatus.cancelled"`` (Python's ``Enum.__str__``), which is NOT
    ``"cancelled"`` — so an enum-valued status read ARMED (a fail-open).
    Comparing the VALUE closes it (MA-5); a plain string status keeps
    working (``str`` has no ``.value``, so the default IS the string).
    """
    return bool(enabled) and getattr(status, "value", status) not in {"cancelled", "stopped"}


def row_next_run(
    config: Any, *, enabled: bool, status: str | None
) -> tuple[str | None, str | None, str]:
    """ONE next-fire value for EVERY surface.

    Computes from the STORED config via ``_compute_next_run`` and applies
    the M-A armed gate: a disarmed row renders NO next-fire (None, None).
    Returns ``(local_iso, utc_iso, tz_warning)``.
    """
    # The tz_warning is a property of the STORED CONFIG (it explains
    # how the stored timezone was resolved), not of the armed state — so a
    # disarmed (paused/cancelled/stopped) row keeps its warning while the
    # two fire instants are nulled.  Only the fire instants are gated on
    # armed state.
    _local, _utc, warning = _compute_next_run(config if isinstance(config, dict) else {})
    if not is_armed(enabled, status):
        return None, None, warning
    return _local, _utc, warning



def _rows_named(repo: Any, label: str, *, exclude_source_id: Any = None) -> list[Any]:


    """Every source row whose name matches ``label`` (paged scan).

    ``get_source_config_by_name`` returns only the FIRST match.  With
    dead labels reusable (a cancelled row keeps its name for history),
    that single row cannot answer "does a LIVE row own this label?" —
    so the namespace questions read the FULL set.

    The scan reads every page (the repository's default limit is a PAGE,
    not a completeness contract — the same discipline the list surfaces
    use).  A scan that cannot run (an unavailable / non-conforming
    repository) FAILS CLOSED: it raises ``LabelNamespaceUnavailable``
    and the caller refuses the operation (never "no conflict").
    """
    rows: list[Any] = []
    offset = 0
    while True:
        try:
            page = list(
                repo.list_source_configs(None, None, SOURCE_CONFIG_PAGE_SIZE, offset) or []
            )
        except Exception as exc:  # noqa: BLE001 — FAIL CLOSED
            logger.warning(
                "scheduling_service: label scan for %r failed (%s) — "
                "raising LabelNamespaceUnavailable (fail-closed)",
                label,
                exc,
            )
            raise LabelNamespaceUnavailable(
                f"label-namespace scan unavailable for {label!r}: {exc}"
            ) from exc
        rows.extend(
            r for r in page
            if getattr(r, "name", None) == label
            and (exclude_source_id is None or getattr(r, "source_id", None) != exclude_source_id)
        )
        # A short page ends the scan; an over-sized page (a repository
        # that ignores the limit) ends it too — the scan never loops on
        # a repository that does not honour the page contract.
        if len(page) != SOURCE_CONFIG_PAGE_SIZE:
            break
        offset += SOURCE_CONFIG_PAGE_SIZE
    return rows


def _live_rows(rows: list[Any]) -> list[Any]:
    """The LIVE subset of ``rows`` — everything that is not cancelled."""
    # NOTE: "namespace-live" (status != cancelled) is DELIBERATELY
    # broader than "armed" (enabled AND status not in
    # {cancelled, stopped}).  A PAUSED row still OWNS its label
    # (it blocks create/rename) while rendering NO next-fire —
    # the v4 record §4.2 excludes only the CANCELLED row from
    # the namespace.  Do not conflate the two predicates.
    return [r for r in rows if getattr(r, "status", None) != _STATUS_CANCELLED]


def live_label_conflict(repo: Any, label: str, *, exclude_source_id: Any = None) -> bool:
    """True when a LIVE row already owns ``label``.

    Create-time uniqueness is scoped to LIVE rows: a CANCELLED row keeps
    its name for history but no longer blocks a new schedule from
    reusing it.  The check spans every source type (the historical
    behaviour was "any row with that name blocks the label").
    """
    return bool(_live_rows(_rows_named(repo, label, exclude_source_id=exclude_source_id)))


def resolve_label_row(repo: Any, label: str, *, exclude_source_id: Any = None) -> Any:
    """Resolve a human LABEL to its row — the LIVE row wins.

    With dead labels reusable, a plain first-match lookup can resolve a
    label to a CANCELLED row while a LIVE row owns the same label — the
    operator would then cancel (or inspect) history instead of the live
    schedule.  This resolver:

    * prefers the LIVE row that owns the label;
    * REFUSES an ambiguity between two LIVE rows (the caller must use
      ``source_id``) — a silent first-match pick would be a guess;
    * falls back to the historical first-match lookup when NO live row
      carries the label, so the terminal-row semantics are preserved
      (cancelling an already-cancelled schedule still resolves to that
      row and still reports "already cancelled").
    """
    live = [
        r
        for r in _live_rows(_rows_named(repo, label, exclude_source_id=exclude_source_id))
        if getattr(r, "source_type", None) == SCHEDULER_SOURCE_TYPE
    ]
    if len(live) > 1:
        raise ValueError(
            f"ambiguous label '{label}': {len(live)} live schedules share it "
            "— use source_id"
        )
    if len(live) == 1:
        return live[0]
    # Historical first-match fallback: runs ONLY when NO live row
    # carries the label AND the scan SUCCEEDED.  A repository
    # error here is fail-closed (refuse), not a silent 500.
    try:
        return repo.get_source_config_by_name(label)
    except Exception as exc:  # noqa: BLE001 — fail closed
        raise LabelNamespaceUnavailable(
            f"label-namespace scan unavailable for {label!r}: {exc}"
        ) from exc


async def _resolve_schedule_ref(schedule_id: str) -> tuple[Any, Any]:
    """Resolve an id-or-label reference to a scheduler row.

    Tries ``source_id`` first, then falls back to the table-level name
    column (the schedule label) — REST DELETE/GET accept either form
    (phase-3 §1.5).  The label branch PREFERS THE LIVE row and refuses
    an ambiguity between two live rows (dead labels are reusable).
    Returns ``(row_or_None, repo)``.
    """
    repo = _require_repo()
    row = _scheduler_row_or_none(await asyncio.to_thread(repo.get_source_config, schedule_id))
    if row is None:
        row = _scheduler_row_or_none(
            await asyncio.to_thread(resolve_label_row, repo, schedule_id)
        )
    return row, repo


async def _evict_and_stop_adapter(source_id: str) -> None:
    """Evict the registry entry FIRST, then drain the captured adapter (§5.2).

    Uses the public ``unregister`` (pops ``_adapters`` and cancels the
    supervisor / autostart tasks synchronously) so concurrent trigger
    lookups lose sight of the adapter immediately, then stops the
    captured reference directly (grace period drains in-flight
    ``_execute_run``). ``stop_adapter`` is deliberately NOT used after
    eviction — it re-looks-up ``_adapters`` and would no-op.
    """
    registry = _require_registry()
    adapter = registry.get(source_id)
    if adapter is None:
        return
    try:
        registry.unregister(source_id)
    except Exception as exc:  # noqa: BLE001 — eviction is best-effort; drain continues
        logger.warning("scheduling_service: unregister failed for %s: %s", source_id, exc)
    try:
        await adapter.stop()
    except Exception as exc:  # noqa: BLE001 — drain failure must not block the DB write
        logger.warning("scheduling_service: adapter drain failed for %s: %s", source_id, exc)


async def _rebuild_register_start(source_id: str, row: Any) -> bool:
    """Create a fresh adapter from the CURRENT persisted config, register, start.

    The rebuild is NEW logic (architecture §5.1): no existing public seam
    rebuilds an adapter outside ``start_all``. Uses the registry's
    ``_create_adapter_from_config`` (read-only use of the existing
    builder — no registry API change) + the public ``register`` /
    ``start_adapter``. Returns True when the adapter is running.
    """
    registry = _require_registry()
    try:
        adapter = await registry._create_adapter_from_config(row)
        if adapter is None:
            raise RuntimeError("adapter builder returned None")
        registry.register(adapter)
    except Exception as exc:  # noqa: BLE001 — create persists regardless; fires on next boot
        logger.warning(
            "scheduling_service: adapter rebuild failed for %s (%s); "
            "schedule persists and will start on next boot",
            source_id,
            exc,
        )
        return False
    try:
        return bool(await registry.start_adapter(source_id))
    except Exception as exc:  # noqa: BLE001 — same boot-fallback contract
        logger.warning(
            "scheduling_service: start_adapter failed for %s (%s); "
            "schedule persists and will start on next boot",
            source_id,
            exc,
        )
        return False


def _last_execution_id(schedule_id: str) -> str | None:
    """Latest ``schedule_executions.execution_id`` by ``triggered_at`` (§5.3 echo)."""
    repo = _require_repo()
    try:
        latest = repo.get_latest_execution(schedule_id)
    except Exception as exc:  # noqa: BLE001 — history echo is best-effort
        logger.warning(
            "scheduling_service: execution lookup failed for %s: %s", schedule_id, exc
        )
        return None
    return latest.execution_id if latest is not None else None


def _last_run_at(schedule_id: str) -> str | None:
    """Latest ``schedule_executions.triggered_at`` for the detail surfaces.

    ASSUMPTION (execution-receipt contract): last-fire and status are
    rendered from ``schedule_executions`` as stored; outcome-truth
    (instance linkage + terminal status) is owned by the
    execution-receipt lane (job d271db9d) — until that lands,
    ``last_execution_status`` is NOT evidence that a turn ran.
    """
    repo = _require_repo()
    try:
        latest = repo.get_latest_execution(schedule_id)
    except Exception as exc:  # noqa: BLE001 — history echo is best-effort
        logger.warning(
            "scheduling_service: execution lookup failed for %s: %s", schedule_id, exc
        )
        return None
    return latest.triggered_at if latest is not None else None


def _last_execution_status(schedule_id: str) -> str | None:
    """The status of the LATEST ``schedule_executions`` row for a schedule.

    Commission ``scheduler-deferred-alarm-delivery`` (decisions.md DEC-12 /
    plan §(c) C4): the deferral visibility surface reports the LAST fire's
    outcome.  It is NOT the delivery's fate — there is no
    delivery-completed callback (the adapter observes enqueues, never
    completions), so the field keeps reading ``deferred`` until the next
    DIRECT dispatch.

    ``triggered`` is the named TELL for a crash between the start row and
    the complete row (the only OPEN state).
    """
    repo = _require_repo()
    try:
        latest = repo.get_latest_execution(schedule_id)
    except Exception as exc:  # noqa: BLE001 — history echo is best-effort
        logger.warning(
            "scheduling_service: execution lookup failed for %s: %s", schedule_id, exc
        )
        return None
    return getattr(latest, "status", None) if latest is not None else None


def _row_to_detail(
    row: Any,
    *,
    tz_warning: str = "",
    last_run_at: str | None = None,
    last_execution_status: str | None = None,
) -> ScheduleDetail:
    """Map a SourceConfig scheduler row onto the canonical ScheduleDetail.

    ``last_run_at`` is computed by the async caller via
    ``asyncio.to_thread(_last_run_at, row.source_id)`` so the DB read
    does not block the event loop; when omitted (e.g. tests calling
    ``_row_to_detail`` directly) the value is ``None`` and the
    ``last_run_at`` echo is suppressed — tests that need the echo
    must compute it themselves and pass it in.

    ``last_execution_status`` follows the same pattern (the async caller
    computes it via ``asyncio.to_thread(_last_execution_status, ...)``).
    ``deferred_count`` is read straight off the row's ``config`` JSON
    (``_defer_count`` — the carrier's authoritative counter).

    The EFFECTIVE recurrence is DERIVED, never echoed raw: a chain-mode
    (windowed) row STORES ``recurrence="once"`` (its ``run_at`` is
    rewritten at each fire), so echoing the stored value told the
    operator "once" about a self-rescheduling weekly task.  The
    derivation is READ-SIDE ONLY — the stored value is never rewritten
    and no row is migrated.

    ASSUMPTION (execution-receipt contract): last-fire and status are
    rendered from ``schedule_executions`` as stored; outcome-truth
    (instance linkage + terminal status) is owned by the
    execution-receipt lane (job d271db9d) — until that lands,
    ``last_execution_status`` is NOT evidence that a turn ran.
    """
    config = row.config or {}
    next_local, next_utc, next_warning = row_next_run(
        config, enabled=getattr(row, "enabled", True), status=getattr(row, "status", None)
    )
    warning = tz_warning or next_warning
    cancelled_at = None
    if row.status == "cancelled":
        cancelled_at = getattr(row, "updated_at", None)
    try:
        deferred_count = int(config.get("_defer_count") or 0)
    except (TypeError, ValueError):
        deferred_count = 0
    view = listing_view(config)
    return ScheduleDetail(
        source_id=row.source_id,
        label=row.name,
        status=row.status,
        recurrence=view["recurrence"],
        local_time=config.get("local_time"),
        timezone=config.get("timezone"),
        weekday=None,  # stored cron DOW is authoritative; weekday echo is create-time only
        cron_expression=config.get("schedule") if config.get("recurrence") == _RECURRENCE_CRON else None,
        instance_mode=config.get("instance_mode"),
        next_run_at_local=next_local,
        next_run_at_utc=next_utc,
        agent=config.get("agent"),
        project_id=view["project_id"],
        last_run_at=last_run_at,
        cancelled_at=cancelled_at,
        tz_warning=warning,
        deferred_count=deferred_count,
        last_execution_status=last_execution_status,
        window=ScheduleWindow(**view["window"]) if view["window"] else None,
        enabled=bool(getattr(row, "enabled", True)),
        armed=is_armed(getattr(row, "enabled", True), getattr(row, "status", None)),
        condition=config.get("condition"),
        system_owned=bool(getattr(row, "system_owned", False)),
        owner=owner_class(row),
        system_key=system_key_of(row),
        condition_summary=condition_summary(
            config.get("condition"), metric=config.get("metric")
        ),
        # The stored priority — the SAME one the write path stores.  The
        # ``type(...) is int`` guard (NOT isinstance) keeps a MALFORMED
        # stored value (the free-form REST config write can plant a string
        # or a bool) from raising inside the projection: an unreadable value
        # renders as "no priority", never as a 500 on the whole list.
        priority=config.get("priority") if type(config.get("priority")) is int else None,
        # THE PROJECTION MUST STOP LYING (leg (i)): a system-owned row's
        # condition is a PROJECTION OF THE REGISTRY SPEC (the boot seeder
        # repairs it back to that literal at every boot), so it is marked
        # CODE-OWNED and the owner is NAMED — the operator can see that the
        # gate is not theirs to set.  An agent-owned row renders normally.
        condition_code_owned=bool(system_key_of(row)) and config.get("condition") is not None,
        condition_code_owner=(
            condition_code_owner(system_key_of(row))
            if (system_key_of(row) and config.get("condition") is not None)
            else None
        ),
    )


def condition_summary(condition: Any, *, metric: str | None = None) -> str | None:
    """One-line human summary of a stored condition block (READ-side only).

    Tolerant: a MALFORMED stored block must still render (the execution
    ledger owns condition_error truth); the summary is presentation, never
    validation.  Two shapes are recognized:

    * the canonical metric condition
      ``{"type": "metric", "metric": <name>, "op": ..., "threshold": ...,
      "on_no_data": ...}`` → ``"metric <name> <op> <threshold>
      (on_no_data=<mode>)"``;
    * anything else → ``json.dumps`` of the block (truncated to a sane
      length) so an unknown shape is still visible, never hidden.

    ``metric`` is the legacy top-level metric echo some rows carried; it is
    used only when the condition block itself names no metric.
    """
    if condition is None:
        return None
    try:
        if isinstance(condition, dict):
            ctype = condition.get("type")
            metric_name = condition.get("metric") or metric
            if ctype == "metric" or (metric_name and "op" in condition):
                op = condition.get("op", "?")
                threshold = condition.get("threshold", "?")
                on_no_data = condition.get("on_no_data", "closed")
                return (
                    f"metric {metric_name or '?'} {op} {threshold} "
                    f"(on_no_data={on_no_data})"
                )
            import json as _json

            text = _json.dumps(condition, sort_keys=True, default=str)
        else:
            text = str(condition)
    except Exception:  # noqa: BLE001 — a summary never raises
        return str(condition)[:200]
    return text if len(text) <= 200 else text[:197] + "..."



# ---------------------------------------------------------------------------
# Service functions (module-level async; phase 3 imports these names verbatim)
# ---------------------------------------------------------------------------


def _validate_condition_shape(condition: Any) -> None:
    """Validate the OPTIONAL fire condition block (SHAPE only — sched-metric-rest).

    Delegates to the frozen ``schedule_condition`` contract: ``parse_condition``
    raises ``ConditionValidationError`` with a ``.code`` in the ``condition_*``
    family and a bounded ``str(exc)``. The failure is re-raised as
    ``ValueError(f"{exc.code}: {exc}")`` — the same ValueError space every
    other create-input error uses, so the REST boundary (routers/schedules.py
    POST) maps the leading code to a 400 with
    ``detail={"code": <condition_ code>, "message": str(e)}``.

    Metric EXISTENCE is deliberately NOT checked here (commission ruling):
    a typo'd metric name is a FIRE-time concern and surfaces later as
    ``condition_error`` in the execution ledger.
    """
    if condition is None:
        return
    # Lazy import: the dependency is frozen and written in parallel
    # (slot sched-metric-condition); importing at module scope would make
    # THIS module unimportable until that branch merges.
    from daemon.services.schedule_condition import (
        ConditionValidationError,
        parse_condition,
    )

    try:
        parse_condition(condition)
    except ConditionValidationError as exc:
        err = ValueError(f"{exc.code}: {exc}")
        # The TYPED code rides ON the exception as well as in its message:
        # the message already LEADS with the code (the router's
        # ``_condition_error_code`` reads that token), but a caller that
        # holds the exception can read ``exc.code`` WITHOUT re-parsing
        # the message.  The message itself is UNCHANGED — the POST
        # handler's 400 body stays byte-identical.
        err.code = exc.code  # type: ignore[attr-defined]
        raise err from exc


async def create_schedule(
    payload: ScheduleCreatePayload | dict,
    *,
    caller_instance_id: str,
    caller_agent_id: str,
) -> ScheduleCreateResponse:
    """Create a schedule row and best-effort start its adapter.

    Raises ``ValueError`` on invalid input (duplicate label, unknown
    agent, bad recurrence/when/timezone-cron mismatch) — callers map to
    4xx / error strings. ``caller_instance_id`` / ``caller_agent_id``
    identify the caller for audit logging; the invoked agent comes from
    ``payload.agent``.
    """
    if isinstance(payload, dict):
        payload = ScheduleCreatePayload.model_validate(payload)

    # (0) Condition SHAPE validation (sched-metric-rest) — before any DB
    # touch, so an invalid block fails fast carrying its condition_ code.
    _validate_condition_shape(payload.condition)

    repo = _require_repo()

    # (1) Label validation + uniqueness (table-level name column IS the label).
    #
    # Uniqueness is scoped to LIVE rows: a CANCELLED row keeps its name
    # for history but no longer OWNS the label — a new schedule may
    # reuse it (the live-preferring label resolver below then resolves
    # the label to the live row, never to the dead one).
    label = payload.label.strip()
    if not label:
        raise ValueError("label must be a non-empty string")
    if await asyncio.to_thread(live_label_conflict, repo, label):
        raise ValueError(f"label already exists: {label}")

    # (2) Fail-fast agent existence (OD-3) — BEFORE any DB write.
    from daemon.registry import get_registry

    if not get_registry().exists(payload.agent):
        raise ValueError(f"agent_id {payload.agent} does not exist")

    # (3) Recurrence shape validation.
    recurrence = payload.recurrence
    if recurrence not in _RECURRENCES:
        raise ValueError(
            f"Invalid recurrence '{recurrence}': expected one of {', '.join(_RECURRENCES)}"
        )
    if recurrence == _RECURRENCE_CRON:
        if not payload.cron_expression:
            raise ValueError("cron_expression is required when recurrence='cron'")
        try:
            zone_probe, zone_name, tz_warning = await _resolve_schedule_timezone(payload.timezone)
            now_probe = datetime.now(zone_probe)
            croniter(payload.cron_expression, now_probe)
        except (CroniterBadCronError, ValueError) as exc:
            raise ValueError(f"Invalid cron_expression '{payload.cron_expression}': {exc}") from exc
        run_at_iso: str | None = None
        cron_expression: str | None = payload.cron_expression
        local_time = ""
    elif recurrence == _RECURRENCE_ONCE:
        if payload.cron_expression:
            raise ValueError("cron_expression is only valid when recurrence='cron'")
        if payload.weekday is not None:
            raise ValueError("weekday is only valid when recurrence='weekly'")
        try:
            parsed_when = datetime.fromisoformat(payload.when.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(
                f"Invalid when '{payload.when}' for recurrence='once': expected ISO 8601"
            ) from exc
        zone, zone_name, tz_warning = await _resolve_schedule_timezone(payload.timezone)
        anchored, anchor_warning = (parsed_when, "")
        if parsed_when.tzinfo is None:
            from daemon.util.tz import anchor_local_to_utc

            anchored, anchor_warning = anchor_local_to_utc(parsed_when, zone)
        tz_warning = tz_warning or anchor_warning
        run_at_iso = anchored.isoformat()
        cron_expression = None
        local_time = payload.when.strip()
    else:  # daily / weekly
        if payload.cron_expression:
            raise ValueError("cron_expression is only valid when recurrence='cron'")
        hour, minute = _parse_hhmm(payload.when)
        zone, zone_name, tz_warning = await _resolve_schedule_timezone(payload.timezone)
        if recurrence == _RECURRENCE_DAILY:
            if payload.weekday is not None:
                raise ValueError("weekday is only valid when recurrence='weekly'")
            cron_expression = f"{minute} {hour} * * *"
        else:
            if payload.weekday is None:
                raise ValueError("weekday is required when recurrence='weekly' (0=Sun..6=Sat)")
            cron_expression = f"{minute} {hour} * * {payload.weekday}"
        run_at_iso = None
        local_time = payload.when.strip()

    if payload.instance_mode not in _VALID_INSTANCE_MODES:
        raise ValueError(
            f"Invalid instance_mode '{payload.instance_mode}': "
            f"expected one of {', '.join(_VALID_INSTANCE_MODES)}"
        )

    # (4) Persist the row.
    config_json = _build_config_json(
        payload=payload,
        zone_name=zone_name,
        run_at_iso=run_at_iso,
        cron_expression=cron_expression,
        local_time=local_time,
    )
    # CREATE-AS-SYSTEM refusal (A1/A2 chokepoint): the create interface may
    # never mint a SYSTEM row — only the daemon-side seeder mints those
    # (``config.system_key`` is the reserved identity).  Defense in depth:
    # the typed payload cannot carry it today, so this pin fires only if a
    # future payload/route leaks the key through.
    assert_not_creating_system_row(config_json)
    # Creator capture (schedule-fire-notify T1): persist the creating
    # instance id as a config-JSON key. REST passes the audit-only
    # REST_CALLER_ID sentinel, which is SUPPRESSED here so REST-created
    # rows carry NO creator_instance_id key (B1).
    if caller_instance_id and caller_instance_id != REST_CALLER_ID:
        config_json["creator_instance_id"] = caller_instance_id
    row = await asyncio.to_thread(
        repo.create_source_config,
        SCHEDULER_SOURCE_TYPE,
        label,
        config_json,
        None,
        True,  # enabled — lifecycle flows through update/cancel, never create
        True,  # autostart — boot filter honours status/enabled
    )

    # (5) Best-effort rebuild + register + start (no daemon restart needed).
    started = False
    try:
        started = await _rebuild_register_start(row.source_id, row)
    except Exception as exc:  # noqa: BLE001 — row persists; adapter fires on next boot
        logger.warning(
            "scheduling_service: post-create start failed for %s: %s", row.source_id, exc
        )

    status = row.status
    if started:
        refreshed = await asyncio.to_thread(repo.get_source_config, row.source_id)
        status = refreshed.status if refreshed is not None else row.status

    # MA-2 — the CREATE echo is ARMED-GATED like every other surface: the
    # repository creates the row ``stopped`` (``repository.py`` writes
    # ``SourceStatus.STOPPED``), so until the adapter ACTUALLY starts the
    # row the echo must render NO next-fire.  The ungated
    # ``_compute_next_run`` answered a next-fire for a disarmed row — the
    # one surface where M-A's "no next-fire on a disarmed row" failed, and
    # it fed the self-alarm resume detector a false "armed" signal.
    next_local, next_utc, next_warning = row_next_run(
        config_json, enabled=True, status=status
    )
    logger.info(
        "scheduling_service: created schedule %s (label=%r, agent=%s, caller=%s/%s, started=%s)",
        row.source_id,
        label,
        payload.agent,
        caller_agent_id,
        caller_instance_id,
        started,
    )
    return ScheduleCreateResponse(
        source_id=row.source_id,
        label=row.name,
        status=status,
        next_run_at_local=next_local,
        next_run_at_utc=next_utc,
        tz_warning=tz_warning or next_warning,
    )


async def cancel_schedule(schedule_id: str) -> ScheduleCancelResponse:
    """Terminal cancel — atomic row write, history preserved, §5.3 echo.

    Raises ``ValueError`` when the reference does not resolve to a
    scheduler row (404) or when the row is already cancelled (409).
    Serializes against ``update_schedule`` / concurrent cancels via the
    shared per-source lock; the cancelled-check runs INSIDE the lock on
    a freshly re-read row.
    """
    row, repo = await _resolve_schedule_ref(schedule_id)
    if row is None:
        raise ValueError(f"Schedule not found: {schedule_id}")

    lock = await _get_source_lock(row.source_id)
    async with lock:
        # Fresh re-read inside the critical section — a concurrent update
        # or cancel may have landed between the outer resolve and the lock.
        row = _scheduler_row_or_none(
            await asyncio.to_thread(repo.get_source_config, row.source_id)
        )
        if row is None:
            raise ValueError(f"Schedule not found: {schedule_id}")
        # C2: SYSTEM-OWNED PROTECTION lives in the SERVICE so every caller
        # (agent tool, REST DELETE, internal) inherits it. Default-REFUSE.
        assert_system_owned_writable(row, operation="cancel")
        if row.status == "cancelled":
            raise ValueError(f"Schedule already cancelled: {row.source_id}")

        # §5.2: evict BEFORE the drain so trigger lookups cannot reach the
        # draining adapter. The atomic cancel write follows the drain so a
        # still-draining execution cannot observe a half-cancelled row.
        await _evict_and_stop_adapter(row.source_id)
        cancelled_row = await asyncio.to_thread(repo.cancel_source_config, row.source_id)
        if cancelled_row is None:
            # Lost a race to a concurrent delete (operators can still purge
            # non-scheduler sources via /api/sources). Surface as 404-shape.
            raise ValueError(f"Schedule not found: {schedule_id}")

    cancelled_at = datetime.now(_stdlib_timezone.utc).isoformat()
    execution_id = await asyncio.to_thread(_last_execution_id, row.source_id)
    logger.info(
        "scheduling_service: cancelled schedule %s (label=%r, last_execution_id=%s)",
        row.source_id,
        row.name,
        execution_id,
    )
    return ScheduleCancelResponse(
        source_id=row.source_id,
        status="cancelled",
        cancelled_at=cancelled_at,
        last_execution_id=execution_id,
    )


#: The C1 binding-carrier metadata keys (byte-matched to
#: ``daemon/sources/mapper.py::_BINDING_METADATA_KEYS`` and the self-alarm
#: bind write at ``daemon/tools/self_alarm.py:968-982``): a supersede
#: release lister keys on the BINDING row (``bound_to_caller`` truthy +
#: ``caller_instance_id == predecessor``), NEVER on the
#: ``config['creator_instance_id']`` creator key (creator ≠ bound — the
#: ENSEMBLE-55 B1 ruling the disk-watchdog release composes with).
_BINDING_METADATA_KEYS_SUPERSEDE: tuple[str, str] = (
    "bound_to_caller",
    "caller_instance_id",
)

_ALREADY_CANCELLED_MARKER = "Schedule already cancelled"


async def release_schedules_for_supersede(instance_id: str) -> dict:
    """Release the ARMED schedules BOUND to a superseded instance.

    The chat-bound-instance supersede composition point (disk-watchdog
    commission, 2026-12-13 — composes with the ENSEMBLE-55 supersede
    arc, R5-shape): the chat ``/new`` path calls this BEFORE it
    terminates the predecessor so no later fire can resolve to a dying
    instance. Idempotent — a second call sees cancelled rows and skips
    them.

    THE PROTECTION RULE (Emperor's ruling, the motivating row is the
    disk-watchdog hourly backstop): a ``system_owned`` schedule row is
    NEVER released here. It is skipped LOUDLY (warning log + receipt
    entry) and left armed; the successor inherits nothing from the
    predecessor's protected rows.

    Per-handle behavior (ENSEMBLE-55 plan §4 R5 contract):
    * the LIST is keyed on the C1 binding carrier — ``instance_mappings``
      rows whose metadata carries ``bound_to_caller`` truthy and whose
      ``caller_instance_id`` equals the predecessor — NEVER the creator
      key;
    * TOCTOU re-resolve: immediately before each cancel the arm's
      CURRENT bound instance is re-read; an arm re-bound to another
      live instance is skipped (``not_released_rebound_to_other``);
    * a row already cancelled is tolerated as success (the service
      raises ``ValueError("Schedule already cancelled: ...")`` — the
      release wrapper treats that exact ValueError as a no-op);
    * every other failure is per-row contained (``errors`` receipt
      entry) — one bad row never blocks the release of the rest.

    Returns a receipt dict: ``{"instance_id", "released", "released_ids",
    "skipped_protected", "not_released_rebound_to_other",
    "already_cancelled", "errors"}``.
    """
    repo = _require_repo()
    receipt: dict = {
        "instance_id": instance_id,
        "released": [],
        "released_ids": [],
        "skipped_protected": [],
        "not_released_rebound_to_other": [],
        "already_cancelled": [],
        "errors": [],
    }
    mappings = await asyncio.to_thread(
        repo.list_instance_mappings_by_instance, instance_id
    )
    candidate_ids: list[str] = []
    for mapping in mappings or []:
        metadata = getattr(mapping, "mapping_metadata", None) or {}
        if not isinstance(metadata, dict):
            continue
        if not metadata.get(_BINDING_METADATA_KEYS_SUPERSEDE[0]):
            continue
        if metadata.get(_BINDING_METADATA_KEYS_SUPERSEDE[1]) != instance_id:
            continue
        source_id = getattr(mapping, "source_id", None)
        if source_id and source_id not in candidate_ids:
            candidate_ids.append(source_id)

    for source_id in candidate_ids:
        try:
            row = _scheduler_row_or_none(
                await asyncio.to_thread(repo.get_source_config, source_id)
            )
            if row is None:
                continue
            if not is_armed(
                getattr(row, "enabled", True), getattr(row, "status", None)
            ):
                continue
            # THE PROTECTION GATE — system rows are NEVER released by the
            # supersede path (Emperor's ruling; the disk-watchdog hourly
            # backstop is the motivating row).  The row-CLASS classifier
            # (A1 chokepoint): ``system_owned is True`` OR a non-null
            # ``config["system_key"]`` — EITHER signal protects.
            if is_system_row(row):
                logger.warning(
                    "supersede release SKIPPED system-owned schedule: "
                    "source_id=%s, label=%r, predecessor_instance=%s "
                    "(system-owned/protected schedule — not "
                    "supersede-releasable; disk-watchdog commission)",
                    source_id,
                    getattr(row, "name", None),
                    instance_id,
                )
                receipt["skipped_protected"].append(
                    {
                        "source_id": source_id,
                        "label": getattr(row, "name", None),
                    }
                )
                continue
            # TOCTOU re-resolve (R5): the arm's CURRENT bound caller must
            # still be the predecessor — a re-bound arm (``_reuse_alarm``)
            # belongs to its new owner now.
            current_mapping = await asyncio.to_thread(
                repo.get_instance_mapping, source_id, source_id
            )
            current_metadata = (
                getattr(current_mapping, "mapping_metadata", None) or {}
                if current_mapping is not None
                else {}
            )
            current_caller = (
                current_metadata.get(_BINDING_METADATA_KEYS_SUPERSEDE[1])
                if isinstance(current_metadata, dict)
                else None
            )
            if current_caller is not None and current_caller != instance_id:
                receipt["not_released_rebound_to_other"].append(
                    {
                        "source_id": source_id,
                        "bound_to": current_caller,
                    }
                )
                continue
            try:
                await cancel_schedule(source_id)
                receipt["released"].append(source_id)
                receipt["released_ids"].append(source_id)
                logger.info(
                    "supersede release: cancelled schedule %s bound to "
                    "superseded instance %s",
                    source_id,
                    instance_id,
                )
            except ValueError as cancelled_exc:
                if _ALREADY_CANCELLED_MARKER in str(cancelled_exc):
                    receipt["already_cancelled"].append(source_id)
                    continue
                raise
        except Exception as exc:  # noqa: BLE001 — per-row containment
            logger.warning(
                "supersede release error for schedule %s (instance %s): %s",
                source_id,
                instance_id,
                type(exc).__name__,
            )
            receipt["errors"].append(
                {"source_id": source_id, "error_class": type(exc).__name__}
            )
    return receipt


async def get_schedule(schedule_id: str) -> ScheduleDetail | None:
    """Fetch one schedule (id or label) with BOTH local + UTC next-run echo.

    Returns ``None`` when the reference does not resolve to a scheduler
    row. Cancelled rows ARE returned (the "did I actually cancel X?"
    path — architecture §3.4).
    """
    row, _repo = await _resolve_schedule_ref(schedule_id)
    if row is None:
        return None
    # W3: compute last_run_at on a worker — the helper does a sync
    # DB read (repo.get_latest_execution) and would otherwise block
    # the event loop on every get_schedule call.
    last_run_at = await asyncio.to_thread(_last_run_at, row.source_id)
    # Deferral visibility (DEC-12): the last fire's outcome — same
    # worker-thread pattern as ``last_run_at`` (a sync DB read).
    last_execution_status = await asyncio.to_thread(
        _last_execution_status, row.source_id
    )
    return _row_to_detail(
        row,
        last_run_at=last_run_at,
        last_execution_status=last_execution_status,
    )


async def list_schedules(
    *,
    project_id: str | None = None,
    status: str | None = None,
    include_cancelled: bool = False,
    caller_agent_id: str | None = None,
) -> list[ScheduleListItem]:
    """List scheduler rows; cancelled hidden by default (ADR-005).

    Filters: ``status`` (exact row status), ``project_id`` (config-JSON
    key match), ``caller_agent_id`` (caller-scoped — matches
    ``config.agent``). ``include_cancelled=True`` un-hides cancelled
    rows. Rows are paged with a fixed page size until a short page: the
    repository's ``list_source_configs`` default is a PAGE of rows
    (``created_at DESC``), not a completeness contract — newer inert
    rows can evict older ones from a single default page (wi-b97ec302),
    so this read must observe every row before filtering.
    """
    from daemon.repositories.source.models import SourceConfig as SourceConfigRow

    repo = _require_repo()
    rows: list[SourceConfigRow] = []
    offset = 0
    while True:
        page = await asyncio.to_thread(
            repo.list_source_configs, None, status, SOURCE_CONFIG_PAGE_SIZE, offset
        )
        rows.extend(page)
        if len(page) < SOURCE_CONFIG_PAGE_SIZE:
            break
        offset += SOURCE_CONFIG_PAGE_SIZE
    items: list[ScheduleListItem] = []
    for row in rows:
        if getattr(row, "source_type", None) != SCHEDULER_SOURCE_TYPE:
            continue
        if not include_cancelled and row.status == "cancelled":
            continue
        config = row.config or {}
        if project_id is not None and config.get("project_id") != project_id:
            continue
        if caller_agent_id is not None and config.get("agent") != caller_agent_id:
            continue
        # W3: compute last_run_at on a worker — same loop-blocking
        # concern as get_schedule. Per-row to_thread is the simplest
        # fix; a future refactor could batch the lookup into a single
        # ``list_latest_executions_by_source`` repository call.
        last_run_at = await asyncio.to_thread(_last_run_at, row.source_id)
        # Deferral visibility (DEC-12) — same worker-thread pattern.
        last_execution_status = await asyncio.to_thread(
            _last_execution_status, row.source_id
        )
        detail = _row_to_detail(
            row,
            last_run_at=last_run_at,
            last_execution_status=last_execution_status,
        )
        items.append(ScheduleListItem(**detail.model_dump()))
    return items


async def update_schedule(
    schedule_id: str,
    payload: ScheduleUpdatePayload | dict,
) -> ScheduleUpdateResponse:
    """Reschedule / re-message / pause / resume under the per-source lock.

    Stop → mutate → (rebuild → register → start) sequence (§8 item 10);
    the registry entry is evicted BEFORE the drain (§5.2). Raises
    ``ValueError`` on unknown reference (404), already-cancelled row
    (409 — cancel is terminal), or invalid payload fields. A fire that
    lands inside the brief rebuild gap is missed and acceptable (§5.1).
    """
    if isinstance(payload, dict):
        payload = ScheduleUpdatePayload.model_validate(payload)

    row, repo = await _resolve_schedule_ref(schedule_id)
    if row is None:
        raise ValueError(f"Schedule not found: {schedule_id}")

    lock = await _get_source_lock(row.source_id)
    async with lock:
        # Fresh re-read inside the critical section.
        row = _scheduler_row_or_none(
            await asyncio.to_thread(repo.get_source_config, row.source_id)
        )
        if row is None:
            raise ValueError(f"Schedule not found: {schedule_id}")
        # C2/A1: SYSTEM-OWNED PROTECTION — the update surface (pause,
        # resume, rename, re-message, reschedule) is equally a mutation.
        # Default-REFUSE with the TYPED verb-family reason code; every
        # caller (tool + REST) inherits this.
        _verb = _update_verb(payload)
        assert_system_owned_writable(row, operation=_verb, verb=_verb)
        if row.status == "cancelled":
            raise ValueError(
                f"Schedule is cancelled and cannot be updated: {row.source_id}"
            )

        # ── the CONDITION channel (first-class) ───────────────────────────
        # OMITTED = leave the stored condition UNCHANGED; EXPLICIT NULL =
        # CLEAR it (the config key is removed); a MAPPING = REPLACE it.
        # The three states are told apart by ``model_fields_set``
        # (pydantic v2) — a plain ``None`` VALUE cannot distinguish an
        # omitted field from an explicit null, and guessing "null means
        # clear" would null out a live gate on every unrelated edit.
        #
        # The SHAPE is validated HERE — before ANY write (and before the
        # adapter is evicted), through the ONE validator
        # (``_validate_condition_shape`` → the frozen schedule_condition
        # contract).  A shape failure raises ``ValueError("condition_ code:
        # ...")`` and the stored row is left UNCHANGED.
        _condition_present = "condition" in payload.model_fields_set
        _condition_value = payload.condition if _condition_present else None
        if _condition_present and _condition_value is not None:
            _validate_condition_shape(_condition_value)

        config = dict(row.config or {})
        tz_warning = ""

        if _condition_present:
            if _condition_value is None:
                # EXPLICIT NULL = CLEAR the gate (the key is REMOVED — a
                # stored null is never meaningful; create omits the key).
                config.pop("condition", None)
            else:
                # A MAPPING = REPLACE the stored condition.
                config["condition"] = dict(_condition_value)

        if payload.timezone is not None and payload.timezone != config.get("timezone"):
            _, zone_name, tz_warning = await _resolve_schedule_timezone(payload.timezone)
            config["timezone"] = zone_name

        when_changed = False
        if payload.when is not None:
            when_text = payload.when.strip()
            recurrence = config.get("recurrence")
            if not when_text:
                raise ValueError("when must be a non-empty string")
            if recurrence == _RECURRENCE_ONCE:
                # Legacy naive-run_at handling: the full 4-step resolver
                # chain (callers: explicit → ``SchedulingConfig
                # .default_timezone`` → host-local → UTC + warning,
                # ``daemon.util.tz.resolve_timezone``) is NOT wired here.
                # ``update_schedule`` accepts ``when`` (the user-supplied
                # local time string) and the row's stored ``timezone`` —
                # we anchor the naive ISO to ``ZoneInfo(timezone)`` when
                # the row has a stored tz, or leave the value untouched
                # if no zone. The full chain (with default + host-local +
                # loud-warning UTC fallback) is the create-side path;
                # ``update_schedule`` does not re-run it on the existing
                # row. Future refactor candidate — wire ``resolve_timezone``
                # here when the update surface wants the same fallback
                # contract as create.
                try:
                    parsed_when = datetime.fromisoformat(when_text.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise ValueError(
                        f"Invalid when '{when_text}' for recurrence='once': expected ISO 8601"
                    ) from exc
                try:
                    zone = ZoneInfo(config.get("timezone")) if config.get("timezone") else None
                except Exception:  # noqa: BLE001
                    zone = None
                anchored = parsed_when
                if parsed_when.tzinfo is None and zone is not None:
                    from daemon.util.tz import anchor_local_to_utc

                    anchored, anchor_warning = anchor_local_to_utc(parsed_when, zone)
                    tz_warning = tz_warning or anchor_warning
                config["run_at"] = anchored.isoformat()
            elif recurrence in (_RECURRENCE_DAILY, _RECURRENCE_WEEKLY):
                hour, minute = _parse_hhmm(when_text)
                cron_expr = config.get("schedule")
                if cron_expr:
                    parts = cron_expr.split()
                    if len(parts) >= 2:
                        parts[0] = str(minute)
                        parts[1] = str(hour)
                        config["schedule"] = " ".join(parts)
            else:
                raise ValueError(
                    f"when is not updatable for recurrence={recurrence!r} (cron schedules "
                    f"are rescheduled via their raw expression)"
                )
            config["local_time"] = when_text
            when_changed = True

        if payload.message is not None:
            if not payload.message.strip():
                raise ValueError("message must be a non-empty string")
            config["message"] = payload.message
        if payload.instance_mode is not None:
            if payload.instance_mode not in _VALID_INSTANCE_MODES:
                raise ValueError(
                    f"Invalid instance_mode '{payload.instance_mode}': "
                    f"expected one of {', '.join(_VALID_INSTANCE_MODES)}"
                )
            config["instance_mode"] = payload.instance_mode
        if payload.priority is not None:
            config["priority"] = payload.priority
        if payload.label is not None:
            new_label = payload.label.strip()
            if not new_label:
                raise ValueError("label must be a non-empty string")
            if new_label != row.name:
                # Same namespace rule as create-time: only a LIVE row
                # blocks the label (a cancelled row keeps its name for
                # history but does not own it).
                if await asyncio.to_thread(
                    live_label_conflict, repo, new_label, exclude_source_id=row.source_id
                ):
                    raise ValueError(f"label already exists: {new_label}")

        was_enabled = bool(row.enabled)
        pausing = payload.paused is True
        resuming = payload.paused is False

        # §5.2: evict BEFORE the drain so no trigger lookup reaches the
        # draining adapter while the config mutates underneath it.
        await _evict_and_stop_adapter(row.source_id)

        if pausing:
            config_enabled = False
            status_value = "stopped"
        elif resuming:
            config_enabled = True
            status_value = "stopped"  # adapter flips to RUNNING on start
        else:
            # Rebuild path without an explicit pause/resume (reschedule /
            # re-message): keep the previous enabled flag so an already
            # paused schedule stays paused after an edit.
            config_enabled = was_enabled
            status_value = "stopped"

        updated = await asyncio.to_thread(
            repo.update_source_config,
            row.source_id,
            None,
            payload.label.strip() if payload.label is not None else None,
            config,
            None,
            config_enabled,
            True,  # autostart preserved
        )
        if updated is None:
            raise ValueError(f"Schedule not found: {schedule_id}")
        # The adapter was drained above, so the row status is explicitly
        # STOPPED regardless of pause/resume/edit (the plan's "let the
        # adapter flip to RUNNING on start" sequence). Without this write
        # the row would keep its stale status (e.g. 'running' for a paused
        # schedule) and mislead the list/detail surfaces.
        await asyncio.to_thread(repo.update_source_status, row.source_id, "stopped", None)

        started = False
        if config_enabled:
            started = await _rebuild_register_start(row.source_id, updated)

        # R2 — the RE-ARM OUTCOME, not a boolean.  Three distinct truths:
        # the adapter was rebuilt AND started (the running gate holds the
        # new condition); the row is PAUSED (there is no running gate to
        # update — a paused row is deliberately not re-armed); or the re-arm
        # FAILED (the row persists; the schedule starts on the next boot).
        # ``last_rearmed_at`` is the TIME OF THE RE-ARM (not of the
        # request) and it stays ``None`` when no re-arm happened.
        #
        # FIX 2 (rev-3): GATE ON ``_condition_present``.  A request that
        # carried NO condition is NOT a gate re-arm — the adapter may be
        # incidentally rebuilt on any update, but that is not a claim about
        # the GATE, and the receipt must not make it.  Emit the fourth state
        # (REARM_NOT_APPLICABLE) and stamp no "last re-armed at".  The REST
        # surface is the REFERENCE (routers/schedules.py already emits
        # "not_applicable"); the service is brought into line here.
        last_rearmed_at: str | None = None
        if not _condition_present:
            rearm_status = REARM_NOT_APPLICABLE
            rearm_detail = (
                "the request carried no condition — no gate re-arm was needed"
            )
            last_rearmed_at = None
        elif not config_enabled:
            rearm_status = REARM_NOT_REARMED_PAUSED
            rearm_detail = (
                "the row is paused (enabled=false) — there is no running "
                "adapter to re-arm"
            )
        elif started:
            rearm_status = REARM_REBUILT_AND_STARTED
            rearm_detail = (
                "the adapter was rebuilt and started with the new config"
            )
            last_rearmed_at = _rearm_timestamp()
        else:
            rearm_status = REARM_FAILED
            rearm_detail = (
                "the adapter could not be rebuilt/started — the row persists "
                "and the schedule starts on the next boot"
            )

        # MA-2 — the echo must reflect the POST-WRITE row.  ``updated`` is
        # the PRE-WRITE snapshot handed back by ``update_source_config``
        # (the status write above ran in its OWN session), so its
        # ``status`` is STALE — reading it reported ``armed`` + a next-fire
        # for a row the DB holds ``stopped``.  Re-read UNCONDITIONALLY
        # after the write; the ``started`` branch re-read it before, and
        # the ``not started`` branch (a pause, or an adapter that failed
        # to start) read the stale snapshot.
        refreshed = await asyncio.to_thread(repo.get_source_config, row.source_id)
        status = refreshed.status if refreshed is not None else updated.status

    next_local, next_utc, next_warning = row_next_run(
        config, enabled=config_enabled, status=status
    )
    logger.info(
        "scheduling_service: updated schedule %s (paused=%s, started=%s, when_changed=%s)",
        row.source_id,
        bool(pausing),
        started,
        when_changed,
    )
    return ScheduleUpdateResponse(
        source_id=updated.source_id,
        label=updated.name,
        status=status,
        paused=not config_enabled,
        next_run_at_local=next_local,
        next_run_at_utc=next_utc,
        tz_warning=tz_warning or next_warning,
        enabled=bool(config_enabled),
        armed=is_armed(config_enabled, status),
        # READ-BACK: the POST-WRITE condition (the DB is the read tier for
        # an agent-owned row — the write tier == the read tier).
        condition=config.get("condition"),
        condition_summary=condition_summary(
            config.get("condition"), metric=config.get("metric")
        ),
        # R1 — the tier the write landed in is DERIVED from the row's owner
        # class (the row was read under the lock, so this is the truth).
        owner=owner_class(row),
        system_key=system_key_of(row),
        # R2 — the re-arm outcome (four states, never a lying boolean).
        rearm_status=rearm_status,
        rearm_detail=rearm_detail,
        # "last re-armed at <ts>" — the time of the RE-ARM (None when no
        # re-arm happened).
        last_rearmed_at=last_rearmed_at,
    )


# ---------------------------------------------------------------------------
# RUN NOW (A4) — the ONE run-now path, shared by the agent tool + REST
# ---------------------------------------------------------------------------
# The run-now verb exists for EVERY schedule row, but its AUTHORITY differs
# by owner class:
#
# * AGENT row — "fire this schedule immediately", exactly the semantics the
#   REST ``POST /schedules/{id}/trigger`` has always had: the live adapter's
#   ``manual_trigger()`` enqueues the fire.  No fence applies (an ordinary
#   schedule fire is not a reclaim lane).
#
# * SYSTEM row — the row belongs to a DAEMON-OWNED lane (the disk-watchdog
#   hourly backstop is member #1).  A run-now here MUST route through the
#   SAME ``pre_dispatch`` fence path an AUTOMATIC fire uses — the owning
#   service's ``run_now()`` (fresh tick -> evaluator -> follow_through ->
#   ``Fences.pre_dispatch`` -> ``dispatch_reclaim_lane``).  It is CALLED,
#   never reimplemented: rule 6 (one lane / 24 h / population, in-process
#   census by typed ``kind=``), rule 3 (in-flight census), the post-void
#   backoff, class admissibility and rule 5's ALWAYS-report receipt all run
#   INSIDE the owning service.  THE DAEMON EVALUATOR IS THE ONLY AUTHORISER:
#   a run-now with no sustained verdict dispatches NOTHING (typed refusal
#   ``SYSTEM_SCHEDULE_RUN_NOW_NOT_AUTHORISED``), and every fence refusal is
#   mapped onto the closed run-now taxonomy (``run_now_refusal_code``).
#
# The owning service's runtime gate mirrors ``disk_watchdog_run_now``: the
# same ari-only caller set (imported lazily — tools->services direction is
# clean, services->tools is not) so the scheduling grant can never become a
# wider door onto a destructive lane than the watchdog's own act tool.


async def run_schedule_now(
    schedule_id: str,
    *,
    caller_instance_id: str = "",
    caller_agent_id: str = "",
    reason: str = "",
) -> dict:
    """Run a schedule NOW through its owner-class-authoritative path (A4).

    Returns a dict receipt:
      * agent row → ``{"owner": "agent", "execution_id": ..., ...}``;
      * system row → the owning service's ``run_now`` outcome
        (``{owner: "system", dispatched: true, lane_ref: ...}``) on success.

    Raises:
      * ``ValueError`` — unknown reference / adapter not running (the 404 /
        503 shapes the ``/trigger`` route already maps);
      * ``SystemScheduleRefused`` — a TYPED run-now refusal: the caller is
        not permitted (``..._NOT_PERMITTED``), the owning service is not
        armed (``..._UNAVAILABLE``), or a fence refused the cycle
        (``..._LANE_IN_FLIGHT`` / ``..._LANE_WINDOW`` / ``..._BACKOFF`` /
        ``..._NOT_AUTHORISED`` / ``..._CONFIG_DEGRADED`` /
        ``..._FENCE_REFUSED``).
    """
    row, repo = await _resolve_schedule_ref(schedule_id)
    if row is None:
        raise ValueError(f"Schedule not found: {schedule_id}")
    if row.status == "cancelled":
        raise ValueError(
            f"Schedule {row.source_id} is cancelled and cannot be run "
            "(cancel is terminal)"
        )

    if not is_system_row(row):
        # AGENT row — the classic manual trigger.  The adapter writes the
        # schedule_executions receipt through its execution_callback.
        registry = _require_registry()
        adapter = registry.get(row.source_id)
        if adapter is None:
            raise ValueError(
                f"Schedule adapter not running: {row.source_id}"
            )
        execution_id = await adapter.manual_trigger()
        return {
            "owner": OWNER_AGENT,
            "source_id": row.source_id,
            "execution_id": execution_id,
            "message": "Schedule triggered successfully",
        }

    # M2 (rule-5 audit): a MANUAL run-now writes the SAME ledger receipt an
    # automatic fire does, so the executions read surface shows it too.
    # started -> dispatched | skipped_by_condition | refused(+ text).
    receipt_execution_id = f"run-now:{uuid.uuid4()}"
    try:
        await asyncio.to_thread(
            repo.record_execution_start,
            schedule_id=row.source_id,
            instance_id=None,
            execution_id=receipt_execution_id,
        )
    except Exception:  # noqa: BLE001 — the audit write is fail-open ONLY here:
        # a run-now receipt failure must not turn an ALLOWED manual request
        # into an error (the fence/authoriser is the authority, not the
        # ledger) — but it IS said.
        logger.warning(
            "run_schedule_now: execution-start receipt failed for %s",
            row.source_id,
            exc_info=True,
        )
        receipt_execution_id = ""

    # SYSTEM row — route through the OWNER's run_now (the SAME fence path an
    # automatic fire uses).  The owner is resolved by SYSTEM KEY through the
    # code-owned registry (M1): a member declares its own service resolver,
    # so a future member needs no edit HERE.  Caller gate first (mirrors the
    # watchdog act tool's runtime gate): the typed refusal is a
    # NOT_PERMITTED receipt.
    try:
        from daemon.tools.disk_watchdog import DISK_WATCHDOG_RUN_NOW_AGENTS

        permitted = caller_agent_id in DISK_WATCHDOG_RUN_NOW_AGENTS
    except Exception:  # noqa: BLE001 — a broken gate is a CLOSED gate
        permitted = False
    if not permitted:
        logger.warning(
            "run_schedule_now refused non-permitted caller on a SYSTEM row: "
            "source_id=%s, caller_agent_id=%s, caller_instance_id=%s",
            row.source_id,
            caller_agent_id or "unknown",
            caller_instance_id or "unknown",
        )
        _close_run_now_receipt(
            repo,
            receipt_execution_id,
            status=_EXEC_STATUS_FAILED,
            error_message=f"{CODE_RUN_NOW_NOT_PERMITTED}: caller not permitted",
        )
        raise SystemScheduleRefused(
            CODE_RUN_NOW_NOT_PERMITTED,
            VERB_RUN_NOW,
            system_key=system_key_of(row),
            source_id=row.source_id,
            message=(
                f"REFUSED [SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED] — "
                f"schedule {getattr(row, 'name', None)!r} belongs to a "
                "SYSTEM-OWNED lane; run-now may only be requested by the "
                "lane owner's permitted callers (the daemon evaluator is "
                "the only authoriser of a reclaim dispatch)"
            ),
        )

    # M1: generic owner resolution by system_key (registry -> resolver).
    # An UNREGISTERED key (a forged key-only row) or a resolver returning
    # None (owner unarmed) is UNAVAILABLE, fail-closed, NO dispatch.
    svc, owner_reason = _resolve_system_row_owner(row)
    if svc is None:
        _close_run_now_receipt(
            repo,
            receipt_execution_id,
            status=_EXEC_STATUS_FAILED,
            error_message=f"{CODE_RUN_NOW_UNAVAILABLE}: {owner_reason}",
        )
        raise SystemScheduleRefused(
            CODE_RUN_NOW_UNAVAILABLE,
            VERB_RUN_NOW,
            system_key=system_key_of(row),
            source_id=row.source_id,
            message=(
                "REFUSED [SYSTEM_SCHEDULE_RUN_NOW_UNAVAILABLE] — "
                f"{owner_reason}; run-now cannot dispatch on an unarmed or "
                "unknown owner (the evaluator remains the only authoriser)"
            ),
        )

    outcome = await svc.run_now(
        reason=reason or f"manual run of system schedule {row.source_id}",
        requester_instance_id=caller_instance_id,
        requester_agent_id=caller_agent_id,
    )
    if isinstance(outcome, dict) and outcome.get("dispatched"):
        _close_run_now_receipt(
            repo,
            receipt_execution_id,
            status=_EXEC_STATUS_DISPATCHED,
            error_message=None,
        )
        return {
            **outcome,
            "owner": OWNER_SYSTEM,
            "source_id": row.source_id,
            "execution_id": receipt_execution_id or outcome.get("lane_ref"),
        }

    # A refusal receipt — classify it onto the closed run-now taxonomy.
    refused_text = ""
    if isinstance(outcome, dict):
        refused_text = str(
            outcome.get("refused")
            or outcome.get("result")
            or ""
        )
    code = _classify_run_now_outcome(outcome, refused_text)
    skipped = code == CODE_RUN_NOW_NOT_AUTHORISED and "no sustained" in refused_text.lower()
    _close_run_now_receipt(
        repo,
        receipt_execution_id,
        status=(
            _EXEC_STATUS_SKIPPED if skipped else _EXEC_STATUS_FAILED
        ),
        error_message=f"{code}: {refused_text or 'no dispatch'}",
    )
    raise SystemScheduleRefused(
        code,
        VERB_RUN_NOW,
        system_key=system_key_of(row),
        source_id=row.source_id,
        message=(
            f"REFUSED [{code}] — run-now on system schedule "
            f"{getattr(row, 'name', None)!r} was refused by the owning "
            f"service's fence/authoriser: {refused_text or 'no dispatch'}"
        ),
    )


#: The ledger statuses the manual run-now receipt writes (closed vocabulary
#: from ``daemon.repositories.source.models.ExecutionStatus``).
_EXEC_STATUS_DISPATCHED = "dispatched"
_EXEC_STATUS_SKIPPED = "skipped_by_condition"
_EXEC_STATUS_FAILED = "failed"


def _close_run_now_receipt(
    repo: Any,
    execution_id: str,
    *,
    status: str,
    error_message: str | None,
) -> None:
    """Close the manual run-now receipt row (fail-open, never raises)."""
    if not execution_id:
        return
    try:
        repo.record_execution_complete(
            execution_id=execution_id,
            status=status,
            error_message=error_message,
        )
    except Exception:  # noqa: BLE001 — the ledger write never masks the outcome
        logger.warning(
            "run_schedule_now: execution-complete receipt failed for %s",
            execution_id,
            exc_info=True,
        )


def _resolve_system_row_owner(row: Any) -> tuple[Any, str]:
    """Resolve the OWNING service of a system row by its system key (M1).

    Returns ``(service, reason)``: ``(svc, "")`` when armed; ``(None,
    <why>)`` when the key is unregistered OR the member's resolver returns
    None (owner unarmed).  Never raises.
    """
    key = system_key_of(row)
    if not key:
        return None, "the row carries no system key (cannot resolve an owner)"
    try:
        from daemon.services.system_schedules.registry import get_definition

        definition = get_definition(key)
    except Exception as exc:  # noqa: BLE001 — fail-closed
        logger.warning(
            "run_schedule_now: registry resolution failed for %s (%s)",
            key,
            type(exc).__name__,
        )
        return None, "the system-schedule registry is unavailable"
    if definition is None:
        logger.warning(
            "run_schedule_now: UNREGISTERED system key %r on %s",
            key,
            getattr(row, "source_id", "?"),
        )
        return None, f"system key {key!r} is not a registered system schedule"
    svc = definition.resolve_owner_service()
    if svc is None:
        return None, (
            f"the owning service for {key!r} ({definition.owner}) is not armed"
        )
    return svc, ""


def _classify_run_now_outcome(outcome: Any, refused_text: str) -> str:
    """The most specific run-now refusal code for an owner outcome.

    Delegates the fence families to ``run_now_refusal_code`` and adds the
    evaluator's "not authorised" / "degraded" shapes (the strings the
    watchdog's ``run_now`` writes into ``result`` / ``refused``).
    """
    code = run_now_refusal_code(refused_text)
    if code != CODE_RUN_NOW_FENCE_REFUSED:
        return code
    text = refused_text.lower()
    if "no sustained" in text or "not authorised" in text:
        return CODE_RUN_NOW_NOT_AUTHORISED
    if "degraded" in text:
        return CODE_RUN_NOW_CONFIG_DEGRADED
    return code
