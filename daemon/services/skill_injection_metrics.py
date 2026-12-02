"""Skill-injection servability counters —
``skill_injection_deactivated_served_total`` /
``skill_injection_deactivated_refused_total``.

Sibling module mirroring ``daemon/services/report_integrity_metrics.py``
and ``daemon/services/schedule_fire_notify_metrics.py``: lock-guarded
module totals, ``record_*`` whole-body try/except (never raise),
``attach_sink``, ``get_*`` / ``reset_*``. The two base strings live HERE
(module-level constants) because ``daemon/constants.py`` is
content-SHA256 sealed — no sealed-file edit.

WHAT THE TWO COUNTERS MEAN
-------------------------

``skill_injection_deactivated_refused_total``
    A NON-SERVABLE candidate was REFUSED at a serving path (the
    auto-search filter, the explicit ``<meta>``-skill path, or the
    low-match name advertiser). The body was never rendered. This is
    the "we caught it" counter — it is expected to be NON-ZERO on a
    live corpus that carries deactivated rows.

``skill_injection_deactivated_served_total``
    THE TRIPWIRE. A non-servable candidate REACHED the serve/render
    boundary — the single choke point where a skill body becomes
    text. The boundary refuses the body (fail-closed), so the body is
    never delivered to the agent; the counter exists so an UPSTREAM
    filter regression is LOUD instead of silent. **Post-fix this MUST
    read 0** — the upstream serving paths drop every non-servable
    candidate before it can reach the boundary.

The two counters are deliberately distinct: a refusal proves the
filter fired; the tripwire proves the filter did NOT fire. A non-zero
tripwire with a zero refusal is the signature of a filter that was
bypassed (or removed).

The ``record_*`` functions never raise; the optional sink runs
SYNCHRONOUSLY on the calling thread and must itself be non-blocking
(a slow sink adds latency to the caller — keep it cheap or attach
none).
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

logger = logging.getLogger(__name__)

#: The TRIPWIRE name — a non-servable candidate reached the serving
#: boundary. Post-fix it MUST read 0.
SKILL_INJECTION_DEACTIVATED_SERVED_TOTAL: str = (
    "skill_injection_deactivated_served_total"
)

#: A non-servable candidate was refused at a serving path.
SKILL_INJECTION_DEACTIVATED_REFUSED_TOTAL: str = (
    "skill_injection_deactivated_refused_total"
)

_total_served: int = 0
_total_refused: int = 0
_lock = threading.Lock()

_sink: Callable[[dict[str, Any]], None] | None = None


def attach_sink(sink: Callable[[dict[str, Any]], None] | None) -> None:
    """Attach (or clear with ``None``) an external metrics sink. Never raises."""
    global _sink
    with _lock:
        _sink = sink


def _record(
    metric_name: str,
    *,
    skill_id: str | None,
    skill_name: str | None,
    reason: str | None,
) -> int:
    """Bump one lock-guarded total, log one line, fan out to the sink.

    Private shared body for :func:`record_deactivated_served` /
    :func:`record_deactivated_refused`. Whole-body guarded —
    observability must never break the injection path.
    """
    global _total_served, _total_refused
    try:
        with _lock:
            if metric_name == SKILL_INJECTION_DEACTIVATED_SERVED_TOTAL:
                _total_served += 1
                new_total = _total_served
            else:
                _total_refused += 1
                new_total = _total_refused
        logger.info(
            "%s=%d skill_id=%s skill_name=%s reason=%s",
            metric_name,
            new_total,
            (skill_id or "-")[:8],
            skill_name or "-",
            reason or "-",
        )
        sink = _sink
        if sink is not None:
            sink(
                {
                    "metric": metric_name,
                    "value": 1,
                    "total": new_total,
                    "skill_id": skill_id,
                    "skill_name": skill_name,
                    "reason": reason,
                }
            )
        return new_total
    except Exception as e:  # pragma: no cover
        logger.debug(
            "skill-injection servability counter failed (non-fatal): %s", e
        )
        return 0


def record_deactivated_served(
    *,
    skill_id: str | None = None,
    skill_name: str | None = None,
    reason: str | None = None,
) -> None:
    """Record one non-servable candidate that reached the serving boundary.

    THE TRIPWIRE. Post-fix this MUST stay at 0 — a non-zero value
    means an upstream serving-path filter regressed. Never raises.
    """
    _record(
        SKILL_INJECTION_DEACTIVATED_SERVED_TOTAL,
        skill_id=skill_id,
        skill_name=skill_name,
        reason=reason,
    )


def record_deactivated_refused(
    *,
    skill_id: str | None = None,
    skill_name: str | None = None,
    reason: str | None = None,
) -> None:
    """Record one non-servable candidate refused at a serving path.

    The body was NOT rendered. Never raises.
    """
    _record(
        SKILL_INJECTION_DEACTIVATED_REFUSED_TOTAL,
        skill_id=skill_id,
        skill_name=skill_name,
        reason=reason,
    )


def get_deactivated_served_total() -> int:
    """Current tripwire total (test/observability read)."""
    with _lock:
        return _total_served


def get_deactivated_refused_total() -> int:
    """Current refusal total (test/observability read)."""
    with _lock:
        return _total_refused


def reset_deactivated_served_total() -> None:
    """Zero the tripwire counter. Test-scoped helper — not for production use."""
    global _total_served
    with _lock:
        _total_served = 0


def reset_deactivated_refused_total() -> None:
    """Zero the refusal counter. Test-scoped helper — not for production use."""
    global _total_refused
    with _lock:
        _total_refused = 0
