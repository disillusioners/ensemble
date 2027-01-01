"""``daemon.services.system_schedules.registry`` — the CODE-OWNED registry
of SYSTEM schedule definitions.

WHAT THIS IS
============
A **system schedule** is a schedule row the DAEMON owns: it is minted by
the daemon (never by an agent), it is ``system_owned=True`` (agent cancel
refuses it, the supersede release skips it), it is bound to NO instance
(the C1 binding carrier is never written for a system row), and it fires
through the CENTRAL polling/event core — the same ``source_configs``
scheduler adapter every other schedule uses (the boot filter honours
``enabled`` / ``autostart`` / ``status``).

This module is the ONE truth of those rows' SHAPE. The boot seeder
(:mod:`daemon.services.system_schedules.seeder`) reads it and converges
the database onto it — every install, with ZERO operator configuration.

THE REGISTRY SHAPE (one frozen dataclass per member)
=====================================================
``SystemScheduleDef`` carries, per member:

* ``key`` — the SYSTEM KEY (``config['system_key']``). This is the
  IDENTITY: the seeder matches rows by it, NEVER by the human label (a
  rename — or a foreign row squatting the label — can never shadow,
  duplicate, or hijack a system row).
* ``label`` — the human label (the mint name).
* ``owner`` — the owning module (documentation + the alert text).
* ``trigger_kind`` — the fire-gate KIND. v1 ships exactly one:
  ``"metric"`` — an EVENT-driven condition (the metric condition
  language of ``daemon/services/schedule_condition.py``), never a cron
  or an interval trigger of its own.
* ``condition`` — the condition expression
  (``{"type": "metric", "metric": ..., "op": ..., "threshold": ...,
  "on_no_data": ...}``).
* ``payload`` — the fired payload (agent, message, recurrence, schedule,
  timezone, local_time, instance_mode).
* ``settings_key_prefix`` — the managed-settings namespace the member's
  thresholds live under (``limits.disk_watchdog`` for member #1).
* ``threshold_keys`` — the managed settings KEYS whose DEFAULTS come
  from the settings registry (the canonical default constant lives in
  ``daemon/constants.py``; the registry never restates a default).
* ``enabled_default`` / ``autostart_default`` — the boot filter's
  predicates (both True: an ensured system row MUST fire).
* ``enabled_resolver`` — an OPTIONAL ``() -> bool`` that says whether
  the member's row must be ENABLED RIGHT NOW. ``None`` (the default)
  means "the row's own ``enabled_default`` decides" — every member that
  ships WITHOUT a resolver behaves exactly as before. A member WITH a
  resolver is one whose enablement is owned by a RUNTIME FLAG: the boot
  seeder reads the resolver instead of re-asserting the static
  ``enabled_default`` (fail-closed: a raising resolver is reported once
  per boot and the row counts as DISABLED), so a row the operator
  turned OFF is never re-enabled by the next boot.

HOW MEMBER #2 IS ADDED (the documented procedure)
==================================================
1. Write the member's ``SystemScheduleDef`` (a frozen dataclass
   instance) with its key, label, owner, trigger kind, condition,
   payload, settings prefix and threshold keys.
2. Append it to :data:`SYSTEM_SCHEDULES`.
3. Nothing else. The boot seeder iterates the registry, so the new
   member is minted (or converged) on the next boot with ZERO
   configuration; the central core starts it through the ordinary boot
   filter (``enabled`` + ``autostart`` + a non-stopped ``status``).
4. OPTIONAL — a member whose enablement is owned by a RUNTIME FLAG
   supplies ``enabled_resolver`` (``() -> bool``, SYNC, fail-closed):
   the boot seeder then reads the resolver instead of re-asserting the
   static ``enabled_default``, so a disarmed flag keeps the row
   DISABLED across boots (and an armed flag keeps it ENABLED).

That is the WHOLE procedure — there is no second table to update, no
per-member wiring in ``daemon/manager.py``, and no per-member code in
the seeder. A member that needs its OWN alerting wires it in its owner
module (the seeder reports its outcome; it never owns an alert path).

MEMBER #1 — the disk cleanup backstop
=====================================
``disk_watchdog_backstop_v1`` — the hourly disk-watchdog backstop. It is
the row the disk-watchdog commission seeded on 2026-12-13; through this
registry it keeps the SAME system key (so existing installs CONVERGE —
never a second row) and its shape is defined ONCE, here.

IMPORT SAFETY
==============
This module imports nothing heavy at module level. The member's OWNER
constants (the published gauge name) are resolved LAZILY, inside the
member builder, so the registry can be imported from the owner's own
module without an import cycle.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Mapping

#: The trigger kind every shipped member uses: an EVENT-driven metric
#: condition (the condition language of ``daemon/services/
#: schedule_condition.py``). A member with a different gate kind adds a
#: new kind here — the seeder is kind-agnostic (it only writes the
#: condition mapping it is handed).
TRIGGER_KIND_METRIC = "metric"


@dataclass(frozen=True)
class SystemScheduleDef:
    """ONE system schedule member (the registry's row shape)."""

    #: The SYSTEM IDENTITY — stored in ``config['system_key']`` and used
    #: as the seeder's match key. NEVER the label.
    key: str
    #: The human label (the mint name).
    label: str
    #: The owning module (documentation + alert attribution).
    owner: str
    #: The fire-gate kind (see :data:`TRIGGER_KIND_METRIC`).
    trigger_kind: str
    #: The condition expression (the metric-condition mapping).
    condition: Mapping[str, Any]
    #: The fired payload (agent / message / recurrence / schedule / ...).
    payload: Mapping[str, Any]
    #: The managed-settings namespace the member's thresholds live under.
    settings_key_prefix: str
    #: The managed settings KEYS whose defaults live in the settings
    #: registry (``daemon/constants.py`` is canonical; the Field
    #: defaults in ``daemon/config.py`` and the ``MANAGED_KEYS`` specs
    #: in ``daemon/services/settings_service.py`` mirror it).
    threshold_keys: tuple[str, ...] = ()
    #: One line describing what the member is for.
    description: str = ""
    #: The boot filter's ``enabled`` predicate (always True today).
    enabled_default: bool = True
    #: The boot filter's ``autostart`` predicate (always True today).
    autostart_default: bool = True
    #: The OWNER-SERVICE resolver (M1, system-schedule-row-class fix pass):
    #: ``() -> Any`` returning the owning service object (or ``None`` when
    #: it is not armed).  The run-now seam resolves the owner by SYSTEM KEY
    #: through this field instead of hard-coding one service module, so a
    #: future member only has to supply its own resolver.  ``None`` (the
    #: default) means "no run-now authority" → the caller fails closed
    #: with ``SYSTEM_SCHEDULE_RUN_NOW_UNAVAILABLE``.
    owner_service_resolver: Callable[[], Any] | None = None
    #: The ENABLEMENT resolver (the OPTIONAL runtime-flag seam).
    #: ``() -> bool`` — ``True`` means the row must be ENABLED, ``False``
    #: means it must be DISABLED. ``None`` (the default) means the row's
    #: own :attr:`enabled_default` decides — the UNCHANGED path for
    #: every member that ships without a resolver (member #1 carries
    #: none and stays byte-identical). A member WITH a resolver is one
    #: whose enablement is owned by a RUNTIME FLAG: the boot seeder
    #: reads it (SYNC, fail-closed — a raising resolver is reported ONCE
    #: per boot and the row counts as DISABLED) instead of re-asserting
    #: ``enabled_default``, so a row the operator turned OFF is never
    #: re-enabled by the next boot.
    enabled_resolver: Callable[[], bool] | None = None

    def resolve_owner_service(self) -> Any:
        """Call the resolver (``None`` when absent or when it returns
        ``None``) — never raises: a broken resolver is an UNAVAILABLE
        owner, not a crash."""
        if self.owner_service_resolver is None:
            return None
        try:
            return self.owner_service_resolver()
        except Exception:  # noqa: BLE001 — fail-closed: unarmed owner
            return None

    def config_json(self) -> dict[str, Any]:
        """The FULL config JSON the row carries (the mint shape).

        ``payload`` + ``condition`` + ``system_key`` — the system key is
        written INTO the config (that is where the identity lives).
        """
        config: dict[str, Any] = dict(self.payload)
        config["condition"] = dict(self.condition)
        config["system_key"] = self.key
        return config

    def expected_config(self) -> dict[str, Any]:
        """The DRIFT CONTRACT — the keys a converged row MUST carry.

        The seeder re-asserts exactly these keys (update-in-place) and
        repairs a row that drifted away from them. The LABEL is
        deliberately NOT part of the contract: the identity is the system
        key, so renaming a protected row can never break (or fork) it.
        """
        return self.config_json()

    def threshold_table(self) -> list[dict[str, Any]]:
        """The member's default-threshold table (key → default).

        The DEFAULTS are read from the canonical constants module — the
        registry never restates a default value (one truth).
        """
        from daemon import constants

        rows: list[dict[str, Any]] = []
        for key in self.threshold_keys:
            # ``limits.disk_watchdog_mount`` → ``DISK_WATCHDOG_MOUNT``
            # (the canonical constant name in ``daemon/constants.py``).
            const_name = key.split(".")[-1].upper()
            rows.append(
                {
                    "settings_key": key,
                    "constant": f"constants.{const_name}",
                    "default": getattr(constants, const_name, None),
                }
            )
        return rows


def _disk_watchdog_backstop_member() -> SystemScheduleDef:
    """MEMBER #1 — the disk cleanup backstop (the hourly row).

    The shape is BYTE-IDENTICAL to the row the disk-watchdog commission
    seeded on 2026-12-13 (same system key, same payload, same
    condition) — so an existing install CONVERGES onto this definition
    instead of growing a second row.

    R5 (disk-cleanup-v2 §8): the payload is HONEST about what the wake
    may do. It runs the status, and it requests a ``timer`` run ONLY
    when WORK IS DUE (a sustained breach OR an aged stage tree) AND the
    timer path can actually dispatch; it NEVER requests ``manual`` (that
    is the operator's bypass) and it NEVER deletes anything itself (the
    evaluator authorises the stage-tree leg and the LANE runs the
    Stage-Tree Close Gate S1-S6); at the critical level it makes NO
    run-now request at all (the metric path owns that bypass), and it
    never reaches the human's chat (the daemon-side critical alert is
    the human channel).
    """
    # The owner's published gauge (resolved lazily — import-safety).
    from daemon.services.disk_watchdog.liveness import GAUGE_WORK_DUE

    # The managed keys (resolved lazily — ONE truth, no drift): the
    # fourteen disk-watchdog knobs the row's thresholds name.
    from daemon.services.disk_watchdog.config import KEYS as _WATCHDOG_KEYS

    return SystemScheduleDef(
        key="disk_watchdog_backstop_v1",
        label="disk-watchdog-backstop",
        owner="daemon.services.disk_watchdog",
        trigger_kind=TRIGGER_KIND_METRIC,
        condition={
            "type": "metric",
            "metric": GAUGE_WORK_DUE,
            "op": "gte",
            "threshold": 1,
            "on_no_data": "closed",
        },
        payload={
            "agent": "ari",
            "message": (
                "Hourly disk-watchdog backstop (the improvement, not the "
                "mechanism). 1) Run disk_watchdog_status. 2) Request "
                "disk_watchdog_run_now with trigger=\"timer\" ONLY when "
                "WORK IS DUE (status.work_due is true: a sustained breach "
                "OR aged_stage_trees.count >= 1) AND the timer path can "
                "actually dispatch: NO reclaim lane is in flight (the "
                "census counts are empty AND every anchors[].admissible is "
                "true), NO anchor is blocking, and the lane is NOT in "
                "backoff (spacing.in_backoff is false, "
                "spacing.next_auto_dispatch_at has passed and "
                "post_void_backoff_until has passed). Otherwise REPORT "
                "ONLY — never force a run. 3) NEVER request "
                "trigger=\"manual\" from this row — the manual trigger is "
                "the operator's bypass and this row is not the operator. "
                "4) You NEVER delete anything yourself: the evaluator "
                "authorises the stage-tree leg and the LANE runs the "
                "Stage-Tree Close Gate S1-S6 "
                "(docs/runbooks/stage-tree-lifecycle.md); this seat only "
                "reports and requests. 5) At the critical level "
                "(verdict.critical or verdict.level == \"critical\") make "
                "NO run-now request: the metric path owns that bypass and "
                "dispatches immediately. 6) Never message the human's "
                "chat from this row — the daemon-side critical alert is "
                "the human channel. The watchdog service owns the "
                "two-sample decision — this schedule is a backstop, not "
                "the mechanism."
            ),
            "timezone": "UTC",
            "recurrence": "cron",
            "local_time": "",
            "instance_mode": "new_instance",
            "schedule": "0 * * * *",
        },
        settings_key_prefix="limits.disk_watchdog",
        threshold_keys=tuple(_WATCHDOG_KEYS),
        description=(
            "Hourly disk-watchdog backstop — fires while the combined "
            "work-due metric is set (sustained breach OR an aged stage "
            "tree >= 24 h). The row is the TIMER for BOTH the "
            "sustained-breach backstop AND the 24 h stage-tree rule: one "
            "combined metric, no OR logic in the condition model. The "
            "wake reports honestly: it requests a timer run only when "
            "the timer path can actually dispatch, and it makes no "
            "run-now request at the critical level (the metric path owns "
            "that bypass)."
        ),
        owner_service_resolver=_disk_watchdog_service,
    )


def _disk_watchdog_service() -> Any:
    """The armed disk-watchdog service handle (``None`` when unarmed).

    Lazy import: the registry imports nothing from the owner at module
    load (import-safety), and the service module itself imports this
    registry.
    """
    from daemon.services.disk_watchdog import get_disk_watchdog

    return get_disk_watchdog()


def _empress_lovely_care_enabled_cached() -> bool:
    """The Empress_Lovely_Care flag — SYNC, CACHE-ONLY (the seeder's seam).

    The seeder's drift check is SYNC, so the ASYNC resolve
    (``empress_lovely_care.is_empress_lovely_care_enabled()``) CANNOT be used here: a
    coroutine's ``.enabled`` would raise ``AttributeError`` inside the
    fail-soft boot block and the row would silently never converge.
    This reads the L5 cache (``cached_flag_state()``) instead — the boot
    re-verify (``daemon/api.py``, before the manager exists) warms that
    cache, so the seed reads a WARM value.

    FAIL-CLOSED: a cold cache, an unreadable state or a raising import
    is DISABLED — never an exception out of the boot path.
    """
    try:
        from daemon.services import empress_lovely_care

        return bool(empress_lovely_care.cached_flag_state().enabled)
    except Exception:  # noqa: BLE001 — fail-closed: the row stays disabled
        return False


def _empress_lovely_care_sweep_member() -> SystemScheduleDef:
    """MEMBER #2 — the Empress_Lovely_Care every-two-hours futurer sweep.

    The row fires the Ari ONCE every two hours while the ensemble is NOT busy
    (``ensemble_workers_busy`` < 1 — the EXISTING F11 family gauge, NO
    new gauge; the owner is
    ``daemon/services/metrics_query/wiring/w2.py``) and while the
    Empress_Lovely_Care flag is ARMED (``enabled_resolver`` — the seeder reads
    the flag's CACHE, so a disarmed flag keeps the row DISABLED across
    boots instead of being re-enabled by the drift repair).

    The fired Ari makes ONE tool call (``futurer_sweep_tick``); the
    daemon does the rest.
    """
    return SystemScheduleDef(
        key="empress_lovely_care_sweep_v1",
        label="empress-lovely-care-futurer-sweep",
        owner="daemon.services.futurer_sweep",
        trigger_kind=TRIGGER_KIND_METRIC,
        condition={
            "type": "metric",
            "metric": "ensemble_workers_busy",
            "op": "lt",
            "threshold": 1,
            "on_no_data": "closed",
        },
        payload={
            "agent": "ari",
            "message": (
                "Empress_Lovely_Care sweep every two hours — call futurer_sweep_tick "
                "exactly once; if it reports UNARMED or DEFERRED stop; "
                "otherwise read the returned status and stop."
            ),
            "timezone": "UTC",
            "recurrence": "cron",
            "local_time": "",
            "instance_mode": "new_instance",
            "schedule": "0 */2 * * *",
        },
        settings_key_prefix="",
        threshold_keys=(),
        description=(
            "Every two hours while ensemble_workers_busy < 1 — the Empress_Lovely_Care "
            "flag gates the row through the member's enabled_resolver "
            "(the seeder reads the flag's cache, so a disarmed flag "
            "keeps the row disabled). The fired Ari makes ONE tool call "
            "(futurer_sweep_tick); the daemon does the rest."
        ),
        enabled_resolver=_empress_lovely_care_enabled_cached,
        owner_service_resolver=None,
    )



#: THE REGISTRY — every system schedule member, in registration order.
#: MEMBER #1 is the disk cleanup backstop (the disk-watchdog commission's
#: row); member #2+ are added by APPENDING a definition here (see the
#: module docstring's "HOW MEMBER #2 IS ADDED").
SYSTEM_SCHEDULES: tuple[SystemScheduleDef, ...] = (
    _disk_watchdog_backstop_member(),
    _empress_lovely_care_sweep_member(),
)

#: MEMBER #1 (named for the callers that want it by name).
DISK_WATCHDOG_BACKSTOP: SystemScheduleDef = SYSTEM_SCHEDULES[0]

#: MEMBER #2 (named for the callers that want it by name) — the
#: Empress_Lovely_Care every-two-hours futurer sweep.
EMPRESS_LOVELY_CARE_SWEEP: SystemScheduleDef = SYSTEM_SCHEDULES[1]


def get_definition(key: str) -> SystemScheduleDef | None:
    """The member with this SYSTEM KEY (``None`` when absent)."""
    for definition in SYSTEM_SCHEDULES:
        if definition.key == key:
            return definition
    return None


def registry_keys() -> tuple[str, ...]:
    """Every registered system key (the registry's identity roster)."""
    return tuple(definition.key for definition in SYSTEM_SCHEDULES)


def default_threshold_table() -> list[dict[str, Any]]:
    """The whole registry's default-threshold table (key → default).

    The DEFAULTS come from ``daemon/constants.py`` (the canonical
    constant) — the settings registry (``MANAGED_KEYS``) and the
    ``LimitsConfig`` Field defaults mirror it.
    """
    rows: list[dict[str, Any]] = []
    for definition in SYSTEM_SCHEDULES:
        for row in definition.threshold_table():
            rows.append({"member": definition.key, **row})
    return rows


__all__ = [
    "DISK_WATCHDOG_BACKSTOP",
    "EMPRESS_LOVELY_CARE_SWEEP",
    "SYSTEM_SCHEDULES",
    "SystemScheduleDef",
    "TRIGGER_KIND_METRIC",
    "default_threshold_table",
    "get_definition",
    "registry_keys",
]
