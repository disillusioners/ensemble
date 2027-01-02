"""``disk_watchdog.config`` — arm-time settings resolution.

Reads the FOURTEEN disk-watchdog managed keys through the ONE-truth chain
(daemon.constants → LimitsConfig → MANAGED_KEYS; DB > env > yaml >
default) via the shared settings resolver, ONCE at arm time (every
key is ``requires_restart=True`` — a boot-applied read; a live re-read
would produce two cadences/threshold-sets in one process, the
``MetricsSampler`` boot-applied-cadence ruling).

ABSENT / INVALID config ⇒ the whole service degrades NEUTRAL, with
the split failure posture the commission pins:

* the DESTRUCTIVE trigger (reclaim dispatch) FAILS CLOSED — refused,
  and the refusal is SAID (an alert is emitted through the same
  alerting path);
* the ALERT path FAILS OPEN — alerting still works and still says so.

Semantic validation on top of the registry ladder (the schema cannot
express cross-key ordering): ``cap_ratio < relay_ratio`` MUST hold.
A violated ordering is an INVALID config → the same NEUTRAL posture.

ONE KEY'S ROLE IS INERT (v0.33.21): ``limits.disk_watchdog_noop_threshold_bytes``
is resolved and carried here exactly as before (the daemon's own
config chain parses the key, its name and its default), but it is NO
LONGER the watchdog's productivity gate. The lane state classifies a
lane as productive from the MEASURED reclaim (a byte figure above zero
AND a real action) — a real but sub-1 GiB reclaim is productive, and a
lane that reclaimed NOTHING is the void. See
:attr:`WatchdogConfig.noop_threshold_bytes`.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

logger = logging.getLogger(__name__)

#: The fourteen managed keys resolved at arm time (order =
#: resolution order: the original six first, then the seven
#: trigger-matrix knobs, then the deleted-open alert threshold).
KEYS: tuple[str, ...] = (
    "limits.disk_watchdog_mount",
    "limits.disk_watchdog_cap_ratio",
    "limits.disk_watchdog_caution_bytes",
    "limits.disk_watchdog_relay_ratio",
    "limits.disk_watchdog_sample_interval_s",
    "limits.disk_watchdog_sustain_s",
    "limits.disk_watchdog_critical_sustain_s",
    "limits.disk_watchdog_min_spacing_s",
    "limits.disk_watchdog_backoff_base_s",
    "limits.disk_watchdog_backoff_cap_s",
    "limits.disk_watchdog_noop_threshold_bytes",
    "limits.disk_watchdog_owner_notice_enabled",
    "limits.disk_watchdog_owner_size_floor_bytes",
    "limits.disk_watchdog_deleted_open_alert_bytes",
    "limits.disk_watchdog_stage_tree_repo",
)


@dataclass(frozen=True)
class WatchdogConfig:
    """The arm-time snapshot of the fourteen resolved managed keys.

    ``valid=False`` marks the NEUTRAL posture: every destructive
    trigger refuses (fail-closed, said via alert) while alerting
    stays available (fail-open). ``invalid_reason`` carries the
    single bounded sentence that says WHY.
    """

    mount: str
    cap_ratio: float
    caution_bytes: int
    relay_ratio: float
    sample_interval_s: int
    sustain_s: int
    # The seven trigger-matrix knobs carry defaults so every existing
    # constructor call keeps working.
    critical_sustain_s: int = 120
    min_spacing_s: int = 900
    backoff_base_s: int = 3600
    backoff_cap_s: int = 21600
    # The reclaim byte floor (managed key
    # ``limits.disk_watchdog_noop_threshold_bytes``, default 1 GiB).
    #
    # ROLE CHANGED (v0.33.21): it is NO LONGER the productivity gate.
    # The knob, its name, its managed key and its default are KEPT
    # EXACTLY AS THEY ARE — the daemon's own config chain reads them
    # (daemon/config.py, daemon/services/settings_service.py,
    # daemon/services/system_locked_settings.py, daemon/constants.py),
    # so the resolution below stays intact. What changed is what the
    # watchdog DOES with the figure: the lane state classifies a lane
    # as productive from the MEASURED reclaim (a byte figure above
    # zero AND a real action) — never from a byte floor. A real but
    # sub-1 GiB reclaim is productive; a lane that reclaimed NOTHING is
    # the void. The knob is inert for classification and remains
    # available as a reporting floor.
    noop_threshold_bytes: int = 1073741824
    owner_notice_enabled: bool = True
    owner_size_floor_bytes: int = 314572800
    # The deleted-but-open alert threshold (R10) — defaulted like the
    # seven above so every existing constructor call keeps working.
    deleted_open_alert_bytes: int = 2147483648
    # Stage-tree census repo root (str): empty = unset → env/walk-up.
    stage_tree_repo: str = ""
    # The consecutive-void cap (M2): after this many CONSECUTIVE
    # ``self-check-stop`` lanes the automatic dispatch is STOPPED with a
    # typed refusal + ONE critical notice — never silent, never per-tick
    # spam. NOT time-based: it lifts ONLY when a productive lane resets
    # the streak. Defaulted (not a managed key): the knob rides the
    # arm-time snapshot with the code default until the constants
    # registry grows the managed key; ``<= 0`` disables the gate.
    void_streak_cap: int = 3
    valid: bool = True
    invalid_reason: str = ""

    def as_dict(self) -> dict:
        return {
            "mount": self.mount,
            "cap_ratio": self.cap_ratio,
            "caution_bytes": self.caution_bytes,
            "relay_ratio": self.relay_ratio,
            "sample_interval_s": self.sample_interval_s,
            "sustain_s": self.sustain_s,
            "critical_sustain_s": self.critical_sustain_s,
            "min_spacing_s": self.min_spacing_s,
            "backoff_base_s": self.backoff_base_s,
            "backoff_cap_s": self.backoff_cap_s,
            "noop_threshold_bytes": self.noop_threshold_bytes,
            "owner_notice_enabled": self.owner_notice_enabled,
            "owner_size_floor_bytes": self.owner_size_floor_bytes,
            "deleted_open_alert_bytes": self.deleted_open_alert_bytes,
        "stage_tree_repo": self.stage_tree_repo,
            "void_streak_cap": self.void_streak_cap,
            "valid": self.valid,
            "invalid_reason": self.invalid_reason,
        }


def resolve_watchdog_config(db_engine: object) -> WatchdogConfig:
    """Resolve the fourteen keys through the shared 4-tier ladder.

    Any failure (missing service, unknown key, bad DB tier, semantic
    ordering violation) yields a ``valid=False`` config — NEVER a
    raise: the caller must be able to construct a degraded service.
    """
    try:
        from daemon.services import settings_service
        from daemon.services.settings_service import SettingsService

        snapshot = settings_service.get_settings_resolution_snapshot()
        overrides = SettingsService(db_engine).get_overrides()
        values: dict[str, object] = {}
        for key in KEYS:
            values[key] = settings_service.resolve(key, snapshot, overrides)[
                "value"
            ]
        # The numeric coercions live INSIDE the containment (fix-round
        # 1): a non-numeric resolved value must degrade NEUTRAL like
        # every other resolution failure — NEVER a raise out of a
        # "never a raise" function.
        mount = str(values["limits.disk_watchdog_mount"])
        cap_ratio = float(values["limits.disk_watchdog_cap_ratio"])
        caution_bytes = int(values["limits.disk_watchdog_caution_bytes"])
        relay_ratio = float(values["limits.disk_watchdog_relay_ratio"])
        sample_interval_s = int(
            values["limits.disk_watchdog_sample_interval_s"]
        )
        sustain_s = int(values["limits.disk_watchdog_sustain_s"])
        critical_sustain_s = int(
            values["limits.disk_watchdog_critical_sustain_s"]
        )
        min_spacing_s = int(values["limits.disk_watchdog_min_spacing_s"])
        backoff_base_s = int(values["limits.disk_watchdog_backoff_base_s"])
        backoff_cap_s = int(values["limits.disk_watchdog_backoff_cap_s"])
        noop_threshold_bytes = int(
            values["limits.disk_watchdog_noop_threshold_bytes"]
        )
        owner_notice_enabled = bool(
            values["limits.disk_watchdog_owner_notice_enabled"]
        )
        owner_size_floor_bytes = int(
            values["limits.disk_watchdog_owner_size_floor_bytes"]
        )
        deleted_open_alert_bytes = int(
            values["limits.disk_watchdog_deleted_open_alert_bytes"]
        )
        stage_tree_repo = str(
            values["limits.disk_watchdog_stage_tree_repo"]
        )
    except Exception as exc:  # noqa: BLE001 — degrade NEUTRAL, never raise
        logger.warning(
            "[disk-watchdog] config resolution FAILED (%s: %s) — "
            "degraded NEUTRAL: dispatch fail-closed, alert fail-open",
            type(exc).__name__,
            exc,
        )
        return WatchdogConfig(
            mount="/",
            cap_ratio=0.0,
            caution_bytes=0,
            relay_ratio=0.0,
            sample_interval_s=60,
            sustain_s=300,
            critical_sustain_s=120,
            min_spacing_s=900,
            backoff_base_s=3600,
            backoff_cap_s=21600,
            noop_threshold_bytes=1073741824,
            owner_notice_enabled=True,
            owner_size_floor_bytes=314572800,
            deleted_open_alert_bytes=2147483648,
            stage_tree_repo="",
            void_streak_cap=3,
            valid=False,
            invalid_reason=(
                f"config resolution failed: {type(exc).__name__}: {exc}"
            ),
        )

    # H6: a mount that does not exist makes every statvfs raise — the
    # watchdog would be BLIND with up=1. Degrade NEUTRAL (the C3 path
    # already alerts on an invalid config).
    if not os.path.isdir(mount):
        reason = f"config INVALID: mount {mount!r} does not exist"
        logger.warning(
            "[disk-watchdog] %s — degraded NEUTRAL: dispatch fail-closed, "
            "alert fail-open",
            reason,
        )
        return WatchdogConfig(
            mount=mount,
            cap_ratio=cap_ratio,
            caution_bytes=caution_bytes,
            relay_ratio=relay_ratio,
            sample_interval_s=sample_interval_s,
            sustain_s=sustain_s,
            critical_sustain_s=critical_sustain_s,
            min_spacing_s=min_spacing_s,
            backoff_base_s=backoff_base_s,
            backoff_cap_s=backoff_cap_s,
            noop_threshold_bytes=noop_threshold_bytes,
            owner_notice_enabled=owner_notice_enabled,
            owner_size_floor_bytes=owner_size_floor_bytes,
            deleted_open_alert_bytes=deleted_open_alert_bytes,
            stage_tree_repo=stage_tree_repo,
            void_streak_cap=3,
            valid=False,
            invalid_reason=reason,
        )

    # Semantic ordering: the relay threshold must sit ABOVE the cap
    # threshold for a meaningful severity ladder (the constants prose
    # pins this; the schema cannot).
    if relay_ratio > 1.0:
        reason = f"config INVALID: relay_ratio {relay_ratio!r} must be <= 1.0"
    elif not (cap_ratio < relay_ratio):
        reason = (
            "config INVALID: relay_ratio "
            f"{relay_ratio!r} must be > cap_ratio {cap_ratio!r}"
        )
    else:
        reason = ""
    if reason:
        logger.warning(
            "[disk-watchdog] %s — degraded NEUTRAL: dispatch "
            "fail-closed, alert fail-open",
            reason,
        )
        return WatchdogConfig(
            mount=mount,
            cap_ratio=cap_ratio,
            caution_bytes=caution_bytes,
            relay_ratio=relay_ratio,
            sample_interval_s=sample_interval_s,
            sustain_s=sustain_s,
            critical_sustain_s=critical_sustain_s,
            min_spacing_s=min_spacing_s,
            backoff_base_s=backoff_base_s,
            backoff_cap_s=backoff_cap_s,
            noop_threshold_bytes=noop_threshold_bytes,
            owner_notice_enabled=owner_notice_enabled,
            owner_size_floor_bytes=owner_size_floor_bytes,
            deleted_open_alert_bytes=deleted_open_alert_bytes,
            stage_tree_repo=stage_tree_repo,
            void_streak_cap=3,
            valid=False,
            invalid_reason=reason,
        )

    return WatchdogConfig(
        mount=mount,
        cap_ratio=cap_ratio,
        caution_bytes=caution_bytes,
        relay_ratio=relay_ratio,
        sample_interval_s=sample_interval_s,
        sustain_s=sustain_s,
        critical_sustain_s=critical_sustain_s,
        min_spacing_s=min_spacing_s,
        backoff_base_s=backoff_base_s,
        backoff_cap_s=backoff_cap_s,
        noop_threshold_bytes=noop_threshold_bytes,
        owner_notice_enabled=owner_notice_enabled,
        owner_size_floor_bytes=owner_size_floor_bytes,
        deleted_open_alert_bytes=deleted_open_alert_bytes,
        stage_tree_repo=stage_tree_repo,
        void_streak_cap=3,
        valid=True,
        invalid_reason="",
    )
