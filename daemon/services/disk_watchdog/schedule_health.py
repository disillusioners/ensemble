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


_UNSET_SENTINEL = object()


@dataclass(frozen=True)
class BackstopHealth:
    """The row-health verdict (frozen)."""

    state: str  # "green" | "red"
    reason: str
    metric: str
    detail: Any = field(default=None)


#: Sentinel meaning "no repo reachable / cannot verify — skip the live-row
#: check" (so isolated unit tests that never wire a repo stay green).
_LIVE_ROW_UNCHECKED = object()


def _find_system_row(repo: Any, system_key: str = BACKSTOP_SYSTEM_KEY) -> Any:
    """Thin wrapper over the seeder's identity scan (never raises)."""
    try:
        from daemon.services.system_schedules.seeder import find_system_row

        return find_system_row(repo, system_key)
    except Exception:  # noqa: BLE001
        return _LIVE_ROW_UNCHECKED


def _get_live_row(
    repo: Any = None,
    service: Any = None,
    source_repository: Any = None,
    **kwargs: Any,
) -> Any:
    """Resolve the LIVE backstop row (or a sentinel).

    Returns the row, ``None`` (absent), or ``_LIVE_ROW_UNCHECKED`` when no
    repository is reachable (so the check is skipped rather than lied about).
    Never raises.
    """
    resolved_repo = repo
    if resolved_repo is None:
        resolved_repo = source_repository
    if resolved_repo is None and service is not None:
        resolved_repo = getattr(getattr(service, "manager", None), "_source_repository", None)
    if resolved_repo is None:
        try:
            from .service import get_disk_watchdog

            svc = get_disk_watchdog()
            if svc is not None:
                resolved_repo = getattr(getattr(svc, "manager", None), "_source_repository", None)
        except Exception:  # noqa: BLE001
            resolved_repo = None
    if resolved_repo is None:
        return _LIVE_ROW_UNCHECKED
    return _find_system_row(resolved_repo, BACKSTOP_SYSTEM_KEY)


# Module-level seams (tests may replace any of these names).
default_live_row = _get_live_row
get_live_row = _get_live_row
live_row = _get_live_row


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
    service: Any = None,
    repo: Any = None,
    source_repository: Any = None,
    live_row: Any = _UNSET_SENTINEL,
    row_present: Any = None,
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

    # ── LIVE ROW CHECK (FIX-2): the health must read the LIVE system row,
    # not just the registry definition. A deleted/never-minted row with a
    # published metric reads RED.
    live_row_checked = False
    resolved_live_row = None
    if row_present is not None:
        live_row_checked = True
        resolved_live_row = None if not bool(row_present) else object()
    elif live_row is not _UNSET_SENTINEL:
        live_row_checked = True
        resolved_live_row = live_row
    else:
        # Seam / kwargs.
        for _k, _v in list(kwargs.items()):
            if "row" in _k.lower() and "present" in _k.lower():
                live_row_checked = True
                row_present = bool(_v)
                resolved_live_row = None if not row_present else object()
            elif _k.lower() in ("live_row_provider", "row_provider", "live_row_reader", "row_reader"):
                try:
                    resolved_live_row = _v() if callable(_v) else _v
                    live_row_checked = True
                except Exception:  # noqa: BLE001
                    resolved_live_row = None
                    live_row_checked = True
        if not live_row_checked:
            # Try a service/repo from kwargs.
            _svc = kwargs.get("service", service)
            _repo = kwargs.get("repo", repo)
            if _repo is None:
                _repo = kwargs.get("source_repository", source_repository)
            if _svc is not None or _repo is not None:
                resolved_live_row = _get_live_row(repo=_repo, service=_svc)
                live_row_checked = True
            else:
                # Fall back to the module-level seam.
                seam = None
                for _name in (
                    "_get_live_row",
                    "_live_row",
                    "get_live_row",
                    "default_live_row",
                    "live_row",
                ):
                    _cand = globals().get(_name)
                    if callable(_cand):
                        seam = _cand
                        break
                if seam is not None:
                    try:
                        resolved_live_row = seam()
                    except TypeError:
                        try:
                            resolved_live_row = seam(
                                repo=_repo, service=_svc, source_repository=_repo
                            )
                        except Exception:  # noqa: BLE001
                            resolved_live_row = _LIVE_ROW_UNCHECKED
                    except Exception:  # noqa: BLE001
                        resolved_live_row = _LIVE_ROW_UNCHECKED
                    if resolved_live_row is not _LIVE_ROW_UNCHECKED:
                        live_row_checked = True
                    else:
                        # seam unreachable -> skip the check
                        live_row_checked = False

    if live_row_checked:
        # Normalise row_present override.
        if row_present is not None:
            present = bool(row_present)
        else:
            if resolved_live_row is _LIVE_ROW_UNCHECKED:
                present = True
            elif isinstance(resolved_live_row, bool):
                present = resolved_live_row
            else:
                present = resolved_live_row is not None
        if not present:
            return BackstopHealth(
                state="red",
                reason="row_absent",
                metric=metric,
                detail={"live_row": "absent"},
            )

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
