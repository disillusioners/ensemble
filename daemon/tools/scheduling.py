"""Agent-facing scheduling tools — the ``scheduling`` category (5 tools).

Thin closure layer over ``daemon.services.scheduling_service``. The tools
inject caller identity (instance id, agent id) and translate user-stated
local times into the canonical payload shape. They NEVER mint jobs and
NEVER touch the HTTP job-creation endpoint — dispatch is the
SchedulerAdapter's job.

House rules honored here (ADR-005):
* Tools NEVER raise — every failure returns an ``"ERROR: {msg}"`` string
  (precedent: ``daemon/tools/time.py``).
``task_schedule(agent_id=None)`` defaults the invoked agent to the
CALLING agent via the factory closure (precedent:
``create_job_tools(..., agent_id, ...)``).
* The tz fallback warning is NEVER suppressed (ADR-002 / OD-4) — it is
  echoed verbatim in every create/update response.
* Cancel is TERMINAL (history preserved, hidden from default list);
  pause/resume via ``task_schedule_update(paused=...)`` is RESUMABLE.
  GC DISCLOSURE (source-gc, board wi-ed230eb4): pause (resumable; a schedule left paused past the configured retention window (default 14d) is garbage-collected — history archived, config removed; resume before then is untouched. To protect a paused schedule, raise SERVICES_SOURCES_GC_TERMINAL_RETENTION_DAYS; recovery after a reap is manual, from the archive.)
* Every echo surface returns BOTH ``next_run_at_local`` (in the
  schedule's timezone) AND ``next_run_at_utc``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated, Any

from pydantic import BaseModel, Field

from ._schema_registry import tool
from ._tool_registry import register_tool_category
from ._truncate import truncate_dict_result

from daemon.services.schedule_row_class import (
    OWNER_AGENT,
    OWNER_SYSTEM,
    VERB_CANCEL,
    VERB_CONDITION_EDIT,
    VERB_RUN_NOW,
    SystemScheduleRefused,
    assert_row_mutable,
    refusal_code_for,
)

_GC_DISCLOSURE = (
    "pause (resumable; a schedule left paused past the configured "
    "retention window (default 14d) is garbage-collected — history "
    "archived, config removed; resume before then is untouched. To "
    "protect a paused schedule, raise "
    "SERVICES_SOURCES_GC_TERMINAL_RETENTION_DAYS; recovery after a "
    "reap is manual, from the archive.)"
)

logger = logging.getLogger(__name__)

CATEGORY_NAME = "Scheduling"
CATEGORY_DOC = """\
Schedule tasks at a specific time (one-shot or recurring daily/weekly/cron).

Tools in this category:
- ``task_schedule``        — create a scheduled task
- ``task_schedule_list``   — list scheduled tasks (cancelled hidden by default)
- ``task_schedule_cancel`` — cancel a scheduled task (terminal, history preserved)
- ``task_schedule_update`` — update a scheduled task (reschedule, pause, resume)
- ``task_schedule_run_now`` — run a scheduled task immediately (system rows
  route through the owning service's fence path; the daemon evaluator is the
  only authoriser)

Timezone rule: a user-stated time (``when``) is interpreted in the
supplied ``timezone``; when omitted, the user timezone setting (the
``/api/settings/timezone`` preference) applies when set, then the
daemon-wide default (``ENSEMBLE_SCHEDULING_DEFAULT_TIMEZONE``), then the
host-local timezone, then UTC — with a loud warning echoed in the
response. Every response surfaces BOTH ``next_run_at_local`` (in the
resolved timezone) AND ``next_run_at_utc``.
"""


def _error(msg: str) -> str:
    """House error envelope — tools never raise."""
    return f"ERROR: {msg}"


# --------------------------------------------------------------------------
# Module-level input models — HOISTED from the factory body.
#
# WHY (c2r-hoist-a): a ``class X(BaseModel)`` statement INSIDE a tool
# factory executes on EVERY factory call, so every graph assembly
# rebuilt this pydantic class from scratch. The process-level schema
# registry (``daemon/tools/_schema_registry.py``) memoises the
# DECORATOR's schema but CANNOT prevent the factory-local class
# statement — that class is the CALLER-supplied ``args_schema``, not a
# decorator-inferred one. At module level the class is built ONCE at
# import, the registry then serves it from cache on every assembly,
# and the agent-visible schema is byte-identical (pinned against the
# BASE fixture ``tests/unit/tools/fixtures/module_level_inputs_a_base.json``
# by ``tests/unit/tools/test_module_level_inputs_a.py``).
# --------------------------------------------------------------------------

class TaskScheduleInput(BaseModel):
    """Input schema for task_schedule."""

    label: Annotated[str, Field(description="Unique human-readable name for the schedule (1-128 chars)")]
    message: Annotated[str, Field(description="The message sent to the agent when the schedule fires")]
    when: Annotated[str, Field(description="User-stated local time: ISO 8601 ('2026-10-15 06:00' or '2026-10-15T06:00:00+07:00') for recurrence=once; 'HH:MM' for daily/weekly")]
    recurrence: Annotated[str, Field(description="once | daily | weekly | cron")]
    timezone: Annotated[str | None, Field(default=None, description="IANA timezone for `when` (e.g. 'Asia/Ho_Chi_Minh'); omit for the tz chain (user timezone setting -> default -> host-local -> UTC with a warning)")]
    weekday: Annotated[int | None, Field(default=None, ge=0, le=6, description="Day of week for recurrence=weekly: 0=Sunday..6=Saturday")]
    cron_expression: Annotated[str | None, Field(default=None, description="Raw cron expression; required when recurrence='cron'")]
    agent_id: Annotated[str | None, Field(default=None, description="Agent to invoke when the schedule fires; omit for yourself (the calling agent)")]
    project_id: Annotated[str | None, Field(default=None, description="Project ID for job routing and list filtering")]
    priority: Annotated[int, Field(default=5, ge=1, le=10, description="Job priority 1-10 (1=lowest, 10=highest)")]
    instance_mode: Annotated[str, Field(default="new_instance", description="new_instance (default) | reuse_instance")]


class TaskScheduleListInput(BaseModel):
    """Input schema for task_schedule_list."""

    status: Annotated[str | None, Field(default=None, description="Filter by status: running | stopped | cancelled")]
    project_id: Annotated[str | None, Field(default=None, description="Filter by project ID")]
    include_cancelled: Annotated[bool, Field(default=False, description="Include cancelled schedules (hidden by default)")]
    agent_id: Annotated[str | None, Field(default=None, description="Filter by invoked agent; omit for yourself (the calling agent)")]


class TaskScheduleCancelInput(BaseModel):
    """Input schema for task_schedule_cancel."""

    source_id: Annotated[str | None, Field(default=None, description="Schedule ID (from task_schedule / task_schedule_list)")]
    label: Annotated[str | None, Field(default=None, description="Schedule label — alternative to source_id (exact match; resolves to the LIVE row that owns it)")]


class TaskScheduleRunNowInput(BaseModel):
    """Input schema for task_schedule_run_now."""

    source_id: Annotated[str | None, Field(default=None, description="Schedule ID (from task_schedule_list)")]
    label: Annotated[str | None, Field(default=None, description="Schedule label — alternative to source_id (exact match; resolves to the LIVE row that owns it)")]
    reason: Annotated[str, Field(default="manual run requested", max_length=500, description="Why the manual run is requested (echoed in the receipt)")]


class TaskScheduleUpdateInput(BaseModel):
    """Input schema for task_schedule_update."""

    source_id: Annotated[str, Field(description="Schedule ID to update")]
    label: Annotated[str | None, Field(default=None, description="Rename the schedule (must stay unique)")]
    message: Annotated[str | None, Field(default=None, description="Replace the fired message")]
    when: Annotated[str | None, Field(default=None, description="New trigger time (ISO 8601 for once; 'HH:MM' for daily/weekly)")]
    timezone: Annotated[str | None, Field(default=None, description="IANA timezone; re-interprets wall-clock times in this timezone")]
    paused: Annotated[bool | None, Field(default=None, description="true = " + _GC_DISCLOSURE + "; false = resume")]
    priority: Annotated[int | None, Field(default=None, ge=1, le=10, description="Job priority 1-10")]
    condition: Annotated[dict[str, Any] | None, Field(default=None, description="Fire CONDITION block that gates the fire: {'type': 'metric', 'metric': <name>, 'op': 'lt|lte|gt|gte|eq', 'threshold': <number>, 'on_no_data': 'open|closed'}. Supplying a block REPLACES the stored condition. OMITTING it leaves the stored condition UNCHANGED (an unrelated edit never clears a live gate). To REMOVE the stored condition use clear_condition=true — a null condition is NOT a removal (null is the omitted value on this channel).")]
    clear_condition: Annotated[bool, Field(default=False, description="REMOVE the stored fire condition (the gate is deleted). Mutually exclusive with `condition`.")]


def create_scheduling_tools(
    scheduling_service: Any,
    *,
    source_repo: Any = None,
    current_instance_id: str = "",
    agent_id: str = "",
    agent_tag: str | None = None,
) -> list:
    """Build the five scheduling tools for one instance/agent.

    Args:
        scheduling_service: The ``daemon.services.scheduling_service``
            module (exposes create_schedule / cancel_schedule /
            get_schedule / list_schedules / update_schedule). Injected
            per-instance from ``InstanceManager.scheduling_service``.
        source_repo: Source repository, used ONLY by
            ``task_schedule_cancel`` to resolve a human label to a
            source_id (exact match on the name column).
        current_instance_id: Caller's instance ID (audit echo only).
        agent_id: Caller's agent ID — the default invoked agent when
            ``task_schedule`` receives ``agent_id=None``. Captured at
            factory time; an agent rename invalidates the closure at
            the next daemon restart (documented, acceptable).
        agent_tag: Caller's version tag. Currently unused by the tools
            themselves; reserved so the factory signature matches the
            other per-instance factories (``create_job_tools`` et al.).

    Returns:
        A list of the five ``@tool``-decorated callables.
    """
    caller_agent_id = agent_id
    caller_instance_id = current_instance_id

    @register_tool_category("scheduling")
    @tool(args_schema=TaskScheduleInput)
    async def task_schedule(
        label: Annotated[str, Field(description="Unique human-readable name for the schedule (1-128 chars)")],
        message: Annotated[str, Field(description="The message sent to the agent when the schedule fires")],
        when: Annotated[str, Field(description="User-stated local time: ISO 8601 for recurrence=once; 'HH:MM' for daily/weekly")],
        recurrence: Annotated[str, Field(description="once | daily | weekly | cron")],
        timezone: Annotated[str | None, Field(default=None, description="IANA timezone for `when`; omit for the tz chain (user setting -> default -> host-local -> UTC)")] = None,
        weekday: Annotated[int | None, Field(default=None, ge=0, le=6, description="0=Sunday..6=Saturday (weekly only)")] = None,
        cron_expression: Annotated[str | None, Field(default=None, description="Raw cron expression; required when recurrence='cron'")] = None,
        agent_id: Annotated[str | None, Field(default=None, description="Agent to invoke; omit for yourself (the calling agent)")] = None,
        project_id: Annotated[str | None, Field(default=None, description="Project ID for job routing and list filtering")] = None,
        priority: Annotated[int, Field(default=5, ge=1, le=10, description="Job priority 1-10")] = 5,
        instance_mode: Annotated[str, Field(default="new_instance", description="new_instance (default) | reuse_instance")] = "new_instance",
    ) -> dict:
        """Create a scheduled task. Use tool_help("task_schedule") for details."""
        try:
            from daemon.services.scheduling_service import ScheduleCreatePayload

            payload = ScheduleCreatePayload(
                label=label,
                agent=agent_id or caller_agent_id,
                message=message,
                when=when,
                timezone=timezone,
                recurrence=recurrence,
                weekday=weekday,
                cron_expression=cron_expression,
                project_id=project_id,
                priority=priority,
                instance_mode=instance_mode,
            )
            result = await scheduling_service.create_schedule(
                payload,
                caller_instance_id=caller_instance_id,
                caller_agent_id=caller_agent_id,
            )
            return result.model_dump()
        except Exception as exc:  # noqa: BLE001 — house pattern: error string, never raise
            return _error(str(exc))

    @register_tool_category("scheduling")
    @tool(args_schema=TaskScheduleListInput)
    async def task_schedule_list(
        status: Annotated[str | None, Field(default=None, description="Filter by status: running | stopped | cancelled")] = None,
        project_id: Annotated[str | None, Field(default=None, description="Filter by project ID")] = None,
        include_cancelled: Annotated[bool, Field(default=False, description="Include cancelled schedules (hidden by default)")] = False,
        agent_id: Annotated[str | None, Field(default=None, description="Filter by invoked agent; omit for yourself (the calling agent)")] = None,
    ) -> dict:
        """List scheduled tasks (cancelled hidden by default). Use tool_help("task_schedule_list") for details."""
        try:
            items = await scheduling_service.list_schedules(
                project_id=project_id,
                status=status,
                include_cancelled=include_cancelled,
                caller_agent_id=agent_id or caller_agent_id,
            )
            result = {
                "schedules": [item.model_dump() for item in items],
                "count": len(items),
            }
            return truncate_dict_result(result, "schedules")
        except Exception as exc:  # noqa: BLE001 — house pattern: error string, never raise
            return _error(str(exc))

    @register_tool_category("scheduling")
    @tool(args_schema=TaskScheduleCancelInput)
    async def task_schedule_cancel(
        source_id: Annotated[str | None, Field(default=None, description="Schedule ID")] = None,
        label: Annotated[str | None, Field(default=None, description="Schedule label — alternative to source_id (exact match; resolves to the LIVE row that owns it)")] = None,
    ) -> dict:
        """Cancel a scheduled task (TERMINAL — history is preserved). Use tool_help("task_schedule_cancel") for details."""
        try:
            if (source_id is None) == (label is None):
                return _error(
                    "Provide exactly one of source_id or label "
                    f"(got source_id={source_id!r}, label={label!r})"
                )
            resolved_id = source_id
            resolved_name = label if label is not None else source_id
            resolved_row: Any = None
            if label is not None:
                if source_repo is None:
                    return _error("label resolution unavailable: source repository not wired")
                # MINOR c (review-2026-10-02): the SQLModel sync call
                # ``get_source_config_by_name`` blocks the event loop for
                # the duration of the SQLite/PG round-trip. Wrap in
                # ``asyncio.to_thread`` so the cancel tool's I/O does not
                # stall the agent's turn. One-liner — mirrors the
                # ``to_thread`` discipline in ``daemon/tools/blueprint.py``
                # and elsewhere; this is the only sync call in the
                # async cancel tool, hence the targeted scope.
                #
                # The resolution PREFERS THE LIVE row that owns the label
                # and refuses an ambiguity between two live rows (dead
                # labels are reusable, so a plain first-match lookup can
                # hand back a CANCELLED row while a live schedule owns
                # the same label).  See
                # ``daemon.services.scheduling_service.resolve_label_row``.
                from daemon.services.scheduling_service import resolve_label_row

                resolved_row = await asyncio.to_thread(
                    resolve_label_row, source_repo, label
                )
                if resolved_row is None:
                    return _error(f"No schedule found with label {label!r}")
                resolved_id = resolved_row.source_id
                resolved_name = resolved_row.name
            else:
                # source_id path: resolve the row so the row-class
                # protection gate (below) can read the class before the
                # terminal cancel lands. Read the row via the source
                # repository (the SAME configured repo the label path
                # uses) on a worker thread — no event-loop blocking.
                # An unknown id falls through and lets cancel_schedule
                # raise the existing not-found error (behavior
                # preserved for non-system rows). The service's
                # get_schedule is a fallback ONLY when no repo is
                # wired (partial-init / test doubles).
                if source_repo is not None:
                    resolved_row = await asyncio.to_thread(
                        source_repo.get_source_config, source_id
                    )
                else:
                    try:
                        detail = await scheduling_service.get_schedule(source_id)
                        if detail is not None:
                            resolved_name = detail.label
                            resolved_row = detail
                    except Exception as fallback_exc:  # noqa: BLE001
                        logger.debug(
                            "cancel protection fallback read failed: %s",
                            type(fallback_exc).__name__,
                        )
                if resolved_row is not None:
                    resolved_name = (
                        getattr(resolved_row, "name", None) or source_id
                    )
            # ROW-CLASS PROTECTION (A1/A2 chokepoint): a SYSTEM row
            # (``system_owned`` OR a non-null ``config["system_key"]``) is
            # NOT agent-cancellable — the disk-watchdog hourly backstop is
            # the motivating protected row and "an agent cancels the
            # critical disk lane in one call" must be impossible.  The
            # chokepoint raises the TYPED refusal; the tool MAPS it to a
            # loud terminal error echo (tools never raise). The service
            # inherits the SAME guard for every non-tool caller (default-
            # refuse -> REST 403); the ONLY override is the operator
            # daemon env.
            if resolved_row is not None:
                try:
                    assert_row_mutable(resolved_row, verb=VERB_CANCEL)
                except SystemScheduleRefused as refusal:
                    logger.warning(
                        "task_schedule_cancel refused SYSTEM-OWNED schedule: "
                        "source_id=%s, label=%r, code=%s, caller_agent_id=%s, "
                        "caller_instance_id=%s",
                        resolved_id,
                        resolved_name,
                        refusal.code,
                        caller_agent_id,
                        caller_instance_id,
                    )
                    return _error(str(refusal))
            result = await scheduling_service.cancel_schedule(resolved_id)
            echo: dict[str, Any] = result.model_dump()
            if label is not None:
                echo["label"] = label
            return echo
        except Exception as exc:  # noqa: BLE001 — house pattern: error string, never raise
            return _error(str(exc))

    @register_tool_category("scheduling")
    @tool(args_schema=TaskScheduleUpdateInput)
    async def task_schedule_update(
        source_id: Annotated[str, Field(description="Schedule ID to update")],
        label: Annotated[str | None, Field(default=None, description="Rename the schedule (must stay unique)")] = None,
        message: Annotated[str | None, Field(default=None, description="Replace the fired message")] = None,
        when: Annotated[str | None, Field(default=None, description="New trigger time (ISO 8601 for once; 'HH:MM' for daily/weekly)")] = None,
        timezone: Annotated[str | None, Field(default=None, description="IANA timezone; re-interprets wall-clock times in this timezone")] = None,
        paused: Annotated[bool | None, Field(default=None, description="true = " + _GC_DISCLOSURE + "; false = resume")] = None,
        priority: Annotated[int | None, Field(default=None, ge=1, le=10, description="Job priority 1-10")] = None,
        condition: Annotated[dict[str, Any] | None, Field(default=None, description="Fire condition block that gates the fire ({'type': 'metric', 'metric': ..., 'op': ..., 'threshold': ..., 'on_no_data': ...}); supplying a block REPLACES the stored condition, omitting it leaves it UNCHANGED")] = None,
        clear_condition: Annotated[bool, Field(default=False, description="REMOVE the stored fire condition (mutually exclusive with `condition`)")] = False,
    ) -> dict:
        """Update a scheduled task (reschedule / re-message / pause / resume / condition). Use tool_help("task_schedule_update") for details."""
        try:
            from daemon.services.scheduling_service import (
                ScheduleUpdatePayload,
                condition_tier_note,
            )

            if clear_condition and condition is not None:
                return _error(
                    "condition and clear_condition are mutually exclusive — "
                    "pass a condition block to REPLACE the stored gate, or "
                    "clear_condition=True to REMOVE it"
                )
            payload_fields: dict[str, Any] = {
                "label": label,
                "message": message,
                "when": when,
                "timezone": timezone,
                "paused": paused,
                "priority": priority,
            }
            # ── the CONDITION channel ──────────────────────────────────────
            # OMITTED (neither key) = leave the stored condition UNCHANGED.
            # EXPLICIT CLEAR (``clear_condition=True``) = the payload carries
            # an explicit null, which the service reads as "REMOVE the
            # stored condition" (it tells an omitted field from an explicit
            # null by ``model_fields_set``, NOT by the value).
            # A BLOCK = REPLACE the stored condition.
            #
            # WHY NOT "condition=null means clear": the tool-call layer
            # (langchain ``_parse_input``) hands the function the field's
            # DEFAULT for every field that has one — so an OMITTED
            # condition and an EXPLICIT null are INDISTINGUISHABLE here.
            # Guessing "null = clear" would silently delete a live gate on
            # every unrelated edit; the explicit boolean is the honest
            # channel.
            if clear_condition:
                payload_fields["condition"] = None
            elif condition is not None:
                payload_fields["condition"] = condition
            payload = ScheduleUpdatePayload(**payload_fields)
            result = await scheduling_service.update_schedule(source_id, payload)
            echo = result.model_dump()
            # R1 — the receipt NAMES THE TIER the condition landed in: on an
            # agent-owned row the condition is STORED truth (the DB tier) and
            # survives a boot; on a system-owned row the write is REFUSED
            # (below) because the condition there is DERIVED from the
            # registry spec.  One derivation point (the service's
            # ``condition_tier_note``) so the tool and the REST route can
            # never disagree about the tier.
            #
            # FIX 3 (rev-3): GATE on whether THIS request carried a condition.
            # The REST route is the REFERENCE (it gates its tier on
            # `_carries_condition` and returns None for a no-condition write);
            # the tool was the outlier (it set the tier UNCONDITIONALLY).  The
            # tier becomes null for a no-condition write, so the two surfaces
            # AGREE.  The REFUSAL path (below) is UNTOUCHED — it keeps naming
            # the tier AND the code owner; that is the leg that cures anomaly
            # 2fdadb23.  Only the SUCCESS receipt's tier becomes null for a
            # no-condition write.
            if clear_condition or condition is not None:
                echo["condition_tier"] = condition_tier_note(
                    echo.get("owner") or OWNER_AGENT,
                    system_key=echo.get("system_key"),
                )
            else:
                echo["condition_tier"] = None
            # R2 — the receipt carries the RE-ARM OUTCOME (``rearm_status`` /
            # ``rearm_detail`` / ``last_rearmed_at``, straight from the
            # service): did the RUNNING adapter pick the new condition up?
            # Four states, never a boolean that silently lies.
            return echo
        except SystemScheduleRefused as refusal:
            # R1 — a CONDITION-EDIT refusal NAMES THE OWNING SPEC TIER **AND
            # THE CODE OWNER** (the registry member whose spec tier owns the
            # condition — the typed refusal carries the row's system_key):
            # the condition on a system row is not stored truth, it is
            # derived from the daemon's registry spec and the boot seeder
            # REPAIRS any divergent stored value back to the constant at
            # every boot.  The tier statement is added HERE (the tool owns
            # the condition channel) — NOT in
            # ``schedule_row_class.build_refusal_message``, whose text is
            # shared by every verb family.
            if getattr(refusal, "verb", None) == VERB_CONDITION_EDIT:
                from daemon.services.scheduling_service import condition_tier_note

                return _error(
                    f"{refusal} — CONDITION TIER: "
                    f"{condition_tier_note(OWNER_SYSTEM, system_key=getattr(refusal, 'system_key', None))}"
                )
            return _error(str(refusal))
        except Exception as exc:  # noqa: BLE001 — house pattern: error string, never raise
            return _error(str(exc))

    @register_tool_category("scheduling")
    @tool(args_schema=TaskScheduleRunNowInput)
    async def task_schedule_run_now(
        source_id: Annotated[str | None, Field(default=None, description="Schedule ID")] = None,
        label: Annotated[str | None, Field(default=None, description="Schedule label — alternative to source_id (exact match; resolves to the LIVE row that owns it)")] = None,
        reason: Annotated[str, Field(default="manual run requested", max_length=500, description="Why the manual run is requested (echoed in the receipt)")] = "manual run requested",
    ) -> dict:
        """Run a scheduled task NOW (system rows route through the owning service's fence path). Use tool_help("task_schedule_run_now") for details."""
        try:
            if (source_id is None) == (label is None):
                return _error(
                    "Provide exactly one of source_id or label "
                    f"(got source_id={source_id!r}, label={label!r})"
                )
            resolved_id = source_id
            if label is not None:
                if source_repo is None:
                    return _error("label resolution unavailable: source repository not wired")
                from daemon.services.scheduling_service import resolve_label_row

                row = await asyncio.to_thread(resolve_label_row, source_repo, label)
                if row is None:
                    return _error(f"No schedule found with label {label!r}")
                resolved_id = row.source_id
            outcome = await scheduling_service.run_schedule_now(
                resolved_id,
                caller_instance_id=caller_instance_id,
                caller_agent_id=caller_agent_id,
                reason=reason,
            )
            if label is not None and isinstance(outcome, dict):
                outcome = {**outcome, "label": label}
            return outcome
        except SystemScheduleRefused as refusal:
            # TYPED refusal (run-now fence taxonomy / caller gate) — the
            # house error echo carries the code and names the fence.
            return _error(str(refusal))
        except Exception as exc:  # noqa: BLE001 — house pattern: error string, never raise
            return _error(str(exc))

    task_schedule._full_doc_ = """Create a new scheduled task (wall-clock trigger).

The trigger time is interpreted in the supplied timezone; when the
timezone is omitted the tz chain applies (user timezone setting when
set, then the configured default, then host-local detection, then UTC
with a loud warning). The warning is never suppressed — read
`tz_warning` in the response.

Args:
    label: Unique human-readable name (1-128 chars). A label already
        owned by a LIVE schedule is rejected; a CANCELLED schedule keeps
        its name for history but no longer owns it, so the label may be
        reused.
    message: The message sent to the agent when the schedule fires.
    when: User-stated local time. ISO 8601 (naive or tz-aware) for
        recurrence="once"; "HH:MM" for daily/weekly. Ignored for cron.
    recurrence: "once" | "daily" | "weekly" | "cron".
    timezone: IANA name (e.g. "America/New_York"). Omit for the daemon
        default chain.
    weekday: Day of week for recurrence="weekly": 0=Sunday..6=Saturday.
    cron_expression: Raw cron expression; required when recurrence="cron".
    agent_id: Agent to invoke. Omit to schedule for yourself (the
        calling agent).
    project_id: Project ID for job routing and list filtering.
    priority: Job priority 1-10 (default 5).
    instance_mode: "new_instance" (default) or "reuse_instance".

Returns:
    dict with source_id, label, status, next_run_at_local,
    next_run_at_utc (BOTH timezones always present; null when nothing is
    upcoming), and tz_warning (non-empty when the timezone chain fell
    back).

Examples:
    task_schedule(label="morning-briefing", message="Give me a briefing",
                  when="06:00", recurrence="daily")
    task_schedule(label="deploy-reminder", message="Remind the team",
                  when="2026-10-15T14:00:00", recurrence="once",
                  timezone="Europe/Berlin")
    task_schedule(label="friday-rollup", message="Post the weekly rollup",
                  when="16:30", recurrence="weekly", weekday=5)

Error cases (returned as "ERROR: ..." strings, never raised):
    duplicate label, unknown agent, invalid recurrence / when / cron,
    invalid timezone name (falls back to UTC with tz_warning instead).
"""

    task_schedule_list._full_doc_ = """List scheduled tasks.

Cancelled schedules are HIDDEN by default (cancel is terminal — users do
not want to see what they killed); pass include_cancelled=True to audit
them. Every item echoes BOTH next_run_at_local and next_run_at_utc.

Args:
    status: Filter by row status ("running" | "stopped" | "cancelled").
    project_id: Only schedules created for this project.
    include_cancelled: Include cancelled schedules (default False).
    agent_id: Filter by invoked agent. Omit for yourself (the calling
        agent).

Returns:
    dict {"schedules": [...], "count": N}; each schedule carries
    source_id, label, status, recurrence, local_time, timezone,
    next_run_at_local, next_run_at_utc, agent, project_id, last_run_at,
    last_execution_status and window. The recurrence is the EFFECTIVE
    one (a windowed recurring schedule renders as "weekly (windowed)",
    never as "once"), and `window` carries the start/end/weekday/
    timezone when the schedule has one. Large lists are truncated with a
    _pagination hint.

Examples:
    task_schedule_list()
    task_schedule_list(include_cancelled=True)
    task_schedule_list(status="stopped", project_id="my-project")
"""

    task_schedule_cancel._full_doc_ = """Cancel a scheduled task — TERMINAL.

A cancelled schedule NEVER fires again (not after a restart, not after a
re-list). Its execution history is preserved, and cancelled schedules
disappear from the default list. To take a break without losing the
schedule, use task_schedule_update(paused=True) instead — pause is
resumable.

Args:
    source_id: The schedule ID (from task_schedule / task_schedule_list).
    label: The schedule's human-readable name — alternative to source_id.
        Exact match; the label resolves to the LIVE schedule that owns
        it (a cancelled schedule keeps its name for history but no
        longer owns it). If TWO LIVE schedules share the label the call
        is REFUSED (use source_id). Provide exactly one of source_id /
        label.

Returns:
    dict with source_id, status ("cancelled"), cancelled_at, and
    last_execution_id — the most recent execution. A trigger that
    already dispatched its job before the cancel landed still runs;
    cancel that in-flight job directly using last_execution_id.

Examples:
    task_schedule_cancel(source_id="3f2a...")
    task_schedule_cancel(label="morning-briefing")

Error cases (returned as "ERROR: ..." strings): both/neither of
source_id+label, unknown label, unknown schedule, already-cancelled.
"""

    task_schedule_update._full_doc_ = """Update a scheduled task (reschedule / re-message / pause / resume / condition).

Pause is RESUMABLE (the schedule stays, the trigger stops); cancel is
TERMINAL (different tool). A pause survives a daemon restart; resume
picks the schedule back up. Rescheduling a "once" task re-anchors its
run time; rescheduling daily/weekly tasks rewrites their wall-clock
cron while keeping the schedule's timezone.

THE FIRE CONDITION (a gate on the fire)
---------------------------------------
`condition` is a metric-condition block:
{"type": "metric", "metric": <gauge name>, "op": "lt"|"lte"|"gt"|"gte"|"eq",
"threshold": <number>, "on_no_data": "open"|"closed"}.
The schedule only FIRES when the metric comparison holds; on no data the
`on_no_data` policy decides (closed = skip, open = fire).

THREE states, and they are NOT the same:
  * OMIT `condition`        -> the stored condition is left UNCHANGED. An
    unrelated edit (a rename, a re-message, a pause) NEVER clears a live
    gate.
  * PASS a `condition` block -> it REPLACES the stored condition.
  * `clear_condition=True`  -> the stored condition is REMOVED (the gate
    is gone and the schedule fires on its schedule alone).
`condition: null` is NOT a removal: on this channel null IS the omitted
value, so a null condition is a no-op (leave the stored condition alone).
`condition` and `clear_condition` are mutually exclusive.

The condition is validated at the write boundary: an invalid block (an
unknown op, a missing metric name, a non-numeric threshold) is REFUSED
with its typed `condition_*` code and the stored row is left UNCHANGED.
A SYSTEM-OWNED schedule (one the daemon owns, e.g. the hourly disk
watchdog) refuses a condition edit with the typed code
SYSTEM_SCHEDULE_CONDITION_EDIT — and the refusal NAMES THE CODE OWNER
(the registry member that owns the gate, e.g. "the registry spec member
'disk_watchdog_backstop_v1' (owner: daemon.services.disk_watchdog)") plus
the tier statement "condition is derived — the registry spec owns it (...);
the boot seeder repairs this value": on such a row the condition is not
stored truth, it is derived from the daemon's registry spec, so a write
there would be silently erased at the next boot. There is NO way to make
a system row operator-owned (no release/de-seed verb exists), so a
condition on a system row is not something you can write.

THE RECEIPT (read it — it is the truth)
---------------------------------------
The response carries:
  * `condition` / `condition_summary` — the condition as it is now STORED.
  * `condition_tier` — which home the condition lives in: on an
    agent-owned row "row — DB-authoritative, agent-owned" (it is stored
    truth and SURVIVES a boot); on a system row the spec-tier statement
    above.
  * `rearm_status` — whether the RUNNING adapter picked the new condition
    up. FOUR states, never a yes/no:
      "rebuilt_and_started" — the adapter was rebuilt and started with the
        new condition, so the running gate now enforces it;
      "not_rearmed_paused" — the schedule is PAUSED: there is no running
        gate to update, so nothing was re-armed (the stored condition is
        still correct; it takes effect when the schedule is resumed);
      "rearm_failed" — the adapter could not be re-armed. The row IS
        updated, but the running gate still holds the OLD condition until
        the next daemon boot.
      "not_applicable" — the request carried no condition — no gate re-arm
        was needed; the stored condition, if any, is unchanged.
  * `rearm_detail` — a one-line note for the status above.
  * `last_rearmed_at` — the ISO-8601 UTC time OF THE RE-ARM ("last re-armed
    at <ts>"), NOT the time of the request. It is null when NO re-arm
    happened (a paused row, a failed rebuild, a request that carried no
    condition) — it never implies a re-arm that did not occur. It rides
    the receipt only; it is never written into the schedule's stored
    config.

"the row was written" and "the running gate enforces the new condition"
are DIFFERENT facts: trust `rearm_status` and `last_rearmed_at`, not the
absence of an error.

Read the stored condition back with `task_schedule_list` (each item
carries `condition`, `condition_summary`, the stored `priority`, and — for
a daemon-owned row — `condition_code_owned` / `condition_code_owner`: a
system row's condition is CODE-OWNED (the stored value is the registry
spec's, repaired at every boot), so it is marked read-only with its owner
named), or from this tool's own echo.

Args:
    source_id: The schedule ID to update.
    label: Rename the schedule (must stay unique).
    message: Replace the message fired at trigger time.
    when: New trigger time — ISO 8601 for recurrence="once", "HH:MM" for
        daily/weekly.
    timezone: IANA name; re-interprets wall-clock times in this timezone.
    paused: true = pause (resumable); false = resume.
    priority: Job priority 1-10.
    condition: The fire-condition block (replaces the stored one).
    clear_condition: true = remove the stored fire condition.

Returns:
    dict with source_id, label, status, paused, next_run_at_local,
    next_run_at_utc, tz_warning, condition, condition_summary,
    condition_tier, rearm_status, rearm_detail and last_rearmed_at.

Examples:
    task_schedule_update(source_id="3f2a...", when="07:30")
    task_schedule_update(source_id="3f2a...", paused=True)
    task_schedule_update(source_id="3f2a...", paused=False)
    task_schedule_update(source_id="3f2a...",
                         condition={"type": "metric", "metric": "disk_free_gb",
                                    "op": "lt", "threshold": 5,
                                    "on_no_data": "closed"})
    task_schedule_update(source_id="3f2a...", clear_condition=True)

Error cases (returned as "ERROR: ..." strings): unknown schedule,
updating a CANCELLED schedule (terminal — create a new one instead),
duplicate new label, invalid when/timezone, an invalid condition block
(the typed `condition_*` code names the offending field), a condition
edit on a SYSTEM-OWNED schedule (SYSTEM_SCHEDULE_CONDITION_EDIT, naming
the owning spec tier), and `condition` together with `clear_condition`.
"""

    task_schedule_run_now._full_doc_ = """Run a scheduled task NOW.

For an ordinary (agent-owned) schedule this enqueues the fire immediately
— the same behaviour as the REST `POST /schedules/{id}/trigger` route.

For a SYSTEM-OWNED schedule (one minted by the daemon, e.g. the hourly
disk-watchdog backstop) the manual run is bound by the SAME fences an
automatic fire is: a cleanup lane already in flight, the 24h one-lane
window, or the post-void backoff REFUSE the run, and a run with no
sustained breach dispatches nothing — the daemon evaluator remains the
ONLY authoriser of a reclaim dispatch. A system row can be run-now only
by the lane owner's permitted callers (ari), and only the daemon env
override changes that.

Args:
    source_id: The schedule ID (from task_schedule_list).
    label: The schedule's human-readable name — alternative to source_id
        (exact match; resolves to the LIVE row that owns it). Provide
        exactly one of source_id / label.
    reason: Why the manual run is requested (echoed in the receipt).

Returns:
    dict with `owner` ("agent" | "system") and either an `execution_id`
    (agent row) or the owning service's run-now outcome (system row:
    `dispatched`, `lane_ref`, verdict/sample views).

Examples:
    task_schedule_run_now(source_id="3f2a...")
    task_schedule_run_now(label="morning-briefing", reason="catch up")

Error cases (returned as "ERROR: ..." strings): both/neither of
source_id+label, unknown label, unknown schedule, cancelled schedule,
adapter not running, and the TYPED refusal codes
(SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT / _LANE_WINDOW / _BACKOFF /
_NOT_AUTHORISED / _CONFIG_DEGRADED / _NOT_PERMITTED / _UNAVAILABLE /
_FENCE_REFUSED) when the fence or the authoriser refuses.
"""

    return [
        task_schedule,
        task_schedule_list,
        task_schedule_cancel,
        task_schedule_update,
        task_schedule_run_now,
    ]
