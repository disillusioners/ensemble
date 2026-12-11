"""Peak-hours admission predicate for the ``system_background_queue`` lane.

POLICY. The ``system_background_queue`` does NOT pull during peak hours.
This module is the ONE owner of that predicate. It reads the window from
the SYSTEM-DEFAULT project's metadata KV
(``blueprint_peak_hours_start`` / ``_end`` / ``_tz_offset``) via the
injected project repository — the SAME SSOT the Settings UI writes
through ``daemon/routers/settings.py``. There is no second setting and no
hardcoded window here.

ABSENT-WINDOW RULE (fail-OPEN). When the metadata is absent, partially
present, unparsable, unreadable, or the provider is unconfigured, there
is NO window and the gate is ALWAYS ELIGIBLE. A missing setting must
never starve the queue — this is the opposite of the threshold gate's
fail-closed stance. The live DB stores NO peak rows today, so the gate
is inert (always eligible) until an operator saves the window in
Settings -> Blueprint peak hours.

OVERRIDE RULE. A pathological window could hold a job forever. To prevent
that, once a peak hold has lasted ``MAX_CONTINUOUS_HOLD_SECONDS`` (86400s)
the gate OVERRIDES and admits (reason ``peak_hold_overridden``), logging
one warning naming the streak. The streak is process-local and resets on
any out-of-peak evaluation or on an absent window.

LIVE CONSEQUENCE. The live DB stores NO peak rows today, so the gate is
inert — always eligible — until the operator saves the window in
Settings -> Blueprint peak hours.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from daemon import constants

logger = logging.getLogger(__name__)

PEAK_GATED_QUEUE_NAME = "system_background_queue"
PEAK_HOURS_START_KEY = "blueprint_peak_hours_start"
PEAK_HOURS_END_KEY = "blueprint_peak_hours_end"
PEAK_HOURS_TZ_KEY = "blueprint_peak_hours_tz_offset"
MAX_CONTINUOUS_HOLD_SECONDS = 86400
METADATA_TTL_SECONDS = 60.0


@dataclass(frozen=True)
class PeakWindow:
    start: int
    end: int
    tz_offset: int
    source: str


@dataclass(frozen=True)
class PeakVerdict:
    hold: bool
    decision: str
    reason: str
    window: Optional[PeakWindow]
    local_hour: Optional[int]
    hold_streak_seconds: int


# ── Module state ────────────────────────────────────────────────────────

_provider: Callable[[], Any] | None = None
_clock: Callable[[], datetime] | None = None
_cache: tuple[Optional[PeakWindow], float] | None = None
_streak_start: Optional[datetime] = None
_warned_causes: set[str] = set()


def _warn_once(cause: str, message: str) -> None:
    if cause in _warned_causes:
        return
    _warned_causes.add(cause)
    logger.warning(message)


def configure(
    project_repository_provider: Callable[[], Any] | None = None,
    clock: Callable[[], datetime] | None = None,
) -> None:
    global _provider, _clock
    if project_repository_provider is not None:
        _provider = project_repository_provider
    if clock is not None:
        _clock = clock
    invalidate()


def reset_for_tests() -> None:
    global _provider, _clock, _cache, _streak_start, _warned_causes
    _provider = None
    _clock = None
    _cache = None
    _streak_start = None
    _warned_causes = set()


def invalidate() -> None:
    global _cache
    _cache = None


def is_peak_gated_queue(queue_or_name: Any) -> bool:
    if queue_or_name is None:
        return False
    if isinstance(queue_or_name, str):
        name = queue_or_name
    else:
        name = getattr(queue_or_name, "queue_name", None)
    return name == PEAK_GATED_QUEUE_NAME


def resolve_peak_window() -> Optional[PeakWindow]:
    global _cache
    now_mono = time.monotonic()
    if _cache is not None:
        value, expires = _cache
        if now_mono < expires:
            return value

    result: Optional[PeakWindow] = None

    if _provider is None:
        _warn_once("unconfigured", "peak_hours: project_repository provider unconfigured — no peak window (always eligible)")
        result = None
    else:
        provider_raised = False
        try:
            repo = _provider()
        except Exception as exc:  # noqa: BLE001
            _warn_once("read_error", "peak_hours: provider raised (%s) — no peak window (always eligible)" % type(exc).__name__)
            repo = None
            provider_raised = True
        if repo is None and not provider_raised:
            _warn_once("unconfigured", "peak_hours: project_repository provider returned None — no peak window (always eligible)")
            result = None
        elif repo is None and provider_raised:
            result = None
        else:
            pid = constants.SYSTEM_DEFAULT_PROJECT_ID
            try:
                raw_start = repo.get_metadata(pid, PEAK_HOURS_START_KEY)
                raw_end = repo.get_metadata(pid, PEAK_HOURS_END_KEY)
                raw_tz = repo.get_metadata(pid, PEAK_HOURS_TZ_KEY)
            except Exception as exc:  # noqa: BLE001
                _warn_once("read_error", "peak_hours: metadata read raised (%s) — no peak window (always eligible)" % type(exc).__name__)
                raw_start = raw_end = raw_tz = None
                read_failed = True
            else:
                read_failed = False

            if not read_failed:
                present = [raw_start is not None, raw_end is not None, raw_tz is not None]
                if not any(present):
                    _warn_once("all_absent", "peak_hours: all peak-hours keys absent — no peak window (always eligible)")
                    result = None
                elif not all(present):
                    _warn_once("partial", "peak_hours: peak-hours keys partially present — no peak window (always eligible)")
                    result = None
                else:
                    try:
                        start = int(raw_start)
                        end = int(raw_end)
                        tz = int(raw_tz)
                    except (TypeError, ValueError):
                        _warn_once("unparsable", "peak_hours: peak-hours value unparsable — no peak window (always eligible)")
                        result = None
                    else:
                        result = PeakWindow(start=start, end=end, tz_offset=tz, source="metadata")

    _cache = (result, now_mono + METADATA_TTL_SECONDS)
    return result


def _tz(window: PeakWindow) -> timezone:
    return timezone(timedelta(hours=window.tz_offset))


def is_within_peak_window(window: PeakWindow, now: datetime) -> bool:
    local = now.astimezone(timezone(timedelta(hours=window.tz_offset)))
    h = local.hour
    start = window.start
    end = window.end
    if start == end:
        return False
    if start < end:
        return start <= h < end
    return h >= start or h < end


def _reset_streak() -> None:
    global _streak_start
    _streak_start = None


def evaluate_peak_admission(now: Optional[datetime] = None) -> PeakVerdict:
    global _streak_start
    if now is None:
        if _clock is not None:
            now = _clock()
        else:
            now = datetime.now(timezone.utc)

    window = resolve_peak_window()
    if window is None:
        _reset_streak()
        return PeakVerdict(
            hold=False,
            decision="admit",
            reason="none",
            window=None,
            local_hour=None,
            hold_streak_seconds=0,
        )

    in_peak = is_within_peak_window(window, now)
    local_hour = now.astimezone(timezone(timedelta(hours=window.tz_offset))).hour

    if not in_peak:
        _reset_streak()
        return PeakVerdict(
            hold=False,
            decision="admit",
            reason="none",
            window=window,
            local_hour=local_hour,
            hold_streak_seconds=0,
        )

    if _streak_start is None or now < _streak_start:
        _streak_start = now
    streak_seconds = int((now - _streak_start).total_seconds())
    if streak_seconds < 0:
        streak_seconds = 0

    if streak_seconds >= MAX_CONTINUOUS_HOLD_SECONDS:
        logger.warning(
            "peak_hours: peak hold overridden after streak=%s seconds",
            streak_seconds,
        )
        return PeakVerdict(
            hold=False,
            decision="admit",
            reason="peak_hold_overridden",
            window=window,
            local_hour=local_hour,
            hold_streak_seconds=streak_seconds,
        )

    return PeakVerdict(
        hold=True,
        decision="hold",
        reason="peak_hours",
        window=window,
        local_hour=local_hour,
        hold_streak_seconds=streak_seconds,
    )


def emit_peak_receipt(
    logger,
    *,
    verdict: PeakVerdict,
    gate: str,
    job_id: Optional[str] = None,
    project_id: Optional[str] = None,
    level: int = logging.INFO,
) -> None:
    window = verdict.window
    if window is None:
        window_str = "-"
        tz_str = "-"
    else:
        window_str = "%s-%s" % (window.start, window.end)
        tz_str = window.tz_offset
    local_hour = verdict.local_hour
    hour_str = "-" if local_hour is None else local_hour
    job_str = "-" if job_id is None else job_id
    project_str = "-" if project_id is None else project_id
    logger.log(
        level,
        "event=peak_admission_decided gate=%s decision=%s reason=%s window=%s tz_offset=%s local_hour=%s job_id=%s project_id=%s",
        gate,
        verdict.decision,
        verdict.reason,
        window_str,
        tz_str,
        hour_str,
        job_str,
        project_str,
    )
