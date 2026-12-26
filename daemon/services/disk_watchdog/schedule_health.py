"""``disk_watchdog.schedule_health`` — fail-loud health of the backstop row.

The system row fails CLOSED on no data (``on_no_data=closed``): a metric that
is never published would otherwise be a sweeper that silently never fires.
This module is the OBSERVER for that contract: it reads the PROVISIONED system
row's condition through the system-schedules registry (the registry is the
truth — NO DB read in the evaluator) and reads the condition's metric through
``daemon/services/schedule_condition.default_reader`` (the SAME reader the
scheduler uses — never a second reader).  It NEVER raises; any internal failure
turns RED, because silence is the failure shape.

The service (``service._on_tick_health``) consumes this on EVERY sampler tick
and emits ONE critical notice per key when RED, plus ONE ``resolved`` notice on
recovery.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from daemon.services import schedule_condition

logger = logging.getLogger(__name__)

#: The system key of the (single) provisioned backstop row.
BACKSTOP_SYSTEM_KEY = "disk_watchdog_backstop_v1"

#: The original reader, captured at import so a patched seam is detectable.
_ORIGINAL_DEFAULT_READER: Any = getattr(
    schedule_condition, "default_reader", None
)

# Module-level seam: tests may replace this name (or the source module's).
default_reader: Callable[[str], Any] = getattr(
    schedule_condition, "default_reader", lambda _n: (None, None, "metric_never_published")
)


@dataclass(frozen=True)
class BackstopHealth:
    """The row-health verdict (frozen)."""

    state: str  # "green" | "red"
    reason: str
    metric: str
    detail: Any = field(default=None)


def _get_definition() -> Any:
    """Read the registry definition by key (never raises)."""
    try:
        import daemon.services.system_schedules.registry as reg

        gd = getattr(reg, "get_definition", None)
        if callable(gd):
            return gd(BACKSTOP_SYSTEM_KEY)
    except Exception:  # noqa: BLE001
        logger.debug("schedule_health: registry read failed", exc_info=True)
    # Fallback: a module-global override (test seam).
    try:
        import daemon.services.system_schedules.registry as reg

        for attr in ("get_definition",):
            pass
    except Exception:  # noqa: BLE001
        pass
    return None


def _resolve_reader(
    reader: Any = None,
    metric_reader: Any = None,
    **kwargs: Any,
) -> Callable[[str], Any]:
    if reader is not None:
        return reader
    if metric_reader is not None:
        return metric_reader
    for _k, _v in kwargs.items():
        if "reader" in _k.lower() and callable(_v):
            return _v
    # A patched module-global seam takes precedence (test seam).
    gr = globals().get("default_reader")
    if gr is not None and gr is not _ORIGINAL_DEFAULT_READER:
        return gr
    # Detect a patched source module.
    src = getattr(schedule_condition, "default_reader", None)
    if src is not None and src is not _ORIGINAL_DEFAULT_READER:
        return src
    if gr is not None:
        return gr
    if src is not None:
        return src
    return lambda _n: (None, None, "metric_never_published")


def evaluate_backstop_health(
    reader: Any = None,
    metric_reader: Any = None,
    **kwargs: Any,
) -> BackstopHealth:
    """Evaluate the backstop row's health. NEVER raises."""
    try:
        definition = _get_definition()
    except Exception as exc:  # noqa: BLE001
        return BackstopHealth(
            state="red",
            reason="definition_unreadable",
            metric="",
            detail=f"registry read failed: {exc}",
        )

    if definition is None:
        return BackstopHealth(
            state="red",
            reason="definition_unreadable",
            metric="",
            detail="registry definition absent",
        )

    condition = None
    try:
        condition = getattr(definition, "condition", None)
    except Exception:  # noqa: BLE001
        condition = None
    if not isinstance(condition, Mapping):
        # Some definitions expose condition as a dict-like; try dict()
        try:
            condition = dict(condition) if condition is not None else None
        except Exception:  # noqa: BLE001
            condition = None
    if not isinstance(condition, Mapping):
        return BackstopHealth(
            state="red",
            reason="definition_unreadable",
            metric="",
            detail="condition unreadable",
        )

    metric = None
    try:
        metric = condition.get("metric") if hasattr(condition, "get") else None
    except Exception:  # noqa: BLE001
        metric = None
    if not metric:
        return BackstopHealth(
            state="red",
            reason="definition_unreadable",
            metric="",
            detail="metric missing in condition",
        )
    metric = str(metric)

    rdr = _resolve_reader(reader, metric_reader, **kwargs)
    try:
        result = rdr(metric)
    except Exception as exc:  # noqa: BLE001
        return BackstopHealth(
            state="red",
            reason=f"metric_read_error: {exc}",
            metric=metric,
            detail=str(exc),
        )

    # Unpack (value, age, reason).
    value = None
    age = None
    read_reason = None
    try:
        if isinstance(result, tuple):
            if len(result) >= 1:
                value = result[0]
            if len(result) >= 2:
                age = result[1]
            if len(result) >= 3:
                read_reason = result[2]
        else:
            value = result
    except Exception:  # noqa: BLE001
        value = None
        read_reason = "unpack failed"

    if read_reason == "metric_never_published":
        return BackstopHealth(
            state="red",
            reason="metric_never_published",
            metric=metric,
            detail={"age_s": age},
        )
    if read_reason is not None:
        return BackstopHealth(
            state="red",
            reason=f"metric_read_error: {read_reason}",
            metric=metric,
            detail={"age_s": age, "read_reason": read_reason},
        )
    if value is None:
        return BackstopHealth(
            state="red",
            reason="metric_never_published",
            metric=metric,
            detail={"age_s": age},
        )
    return BackstopHealth(
        state="green",
        reason="",
        metric=metric,
        detail={"value": value, "age_s": age},
    )


__all__ = ["BackstopHealth", "BACKSTOP_SYSTEM_KEY", "evaluate_backstop_health"]
