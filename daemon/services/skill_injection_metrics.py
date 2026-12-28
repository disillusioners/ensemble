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
    A NON-SERVABLE (deactivated / non-serving-status) candidate was
    REFUSED at a serving path. The body was never rendered. This is
    the "we caught it" counter — it is expected to be NON-ZERO on a
    live corpus that carries deactivated rows.

    COUNT OWNERSHIP (one event, one count). The LIVE explicit path
    (``instance_messaging`` → ``inject_explicit_skill`` →
    ``SkillCloneService.clone_on_miss_sync``, wired at
    ``manager.py:3012``) is counted in the CLONE SERVICE — it sees the
    retired row FIRST and either substitutes a servable sibling
    (``sibling_substituted``) or refuses (``clone_on_miss_non_servable``).
    The injection service's own gate only counts when the clone
    service is absent (pre-Phase-4 / fixtures) or when it is the one
    that refuses (``explicit_non_servable``); it never re-counts a
    refusal the clone service already recorded, because the clone
    service never hands it a retired row.

``skill_injection_deactivated_served_total``
    THE TRIPWIRE. A non-servable candidate REACHED a serve/render
    boundary — one of the single choke points where a skill body
    becomes text the agent reads (``_format_injection`` in the
    injection service; the auto-load block renderer in
    ``context_messages._build_auto_load_block``). The boundary refuses
    the body (fail-closed), so the body is never delivered to the
    agent; the counter exists so an UPSTREAM filter regression is LOUD
    instead of silent. **Post-fix this MUST read 0** — the upstream
    serving paths drop every non-servable candidate before it can
    reach a boundary.

``skill_injection_declaration_excluded_total``
    A candidate was refused because it carries a DECLARED DISPOSITION
    (the plan-verifier tooling artifact — ``skill_deactivation_manifest``),
    not because it is deactivated. Such a row can be perfectly ACTIVE;
    counting it as "deactivated" would mislabel it, so it gets its own
    counter and its own reason token.

The counters are deliberately distinct: a refusal proves the filter
fired; the tripwire proves the filter did NOT fire. A non-zero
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

#: A candidate was refused for carrying a DECLARED DISPOSITION (a
#: tooling artifact) — it may be perfectly ACTIVE, so it is never
#: counted as "deactivated".
SKILL_INJECTION_DECLARATION_EXCLUDED_TOTAL: str = (
    "skill_injection_declaration_excluded_total"
)

_total_served: int = 0
_total_refused: int = 0
_total_declaration_excluded: int = 0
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
    global _total_served, _total_refused, _total_declaration_excluded
    try:
        with _lock:
            if metric_name == SKILL_INJECTION_DEACTIVATED_SERVED_TOTAL:
                _total_served += 1
                new_total = _total_served
            elif metric_name == SKILL_INJECTION_DECLARATION_EXCLUDED_TOTAL:
                _total_declaration_excluded += 1
                new_total = _total_declaration_excluded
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


def record_declaration_excluded(
    *,
    skill_id: str | None = None,
    skill_name: str | None = None,
    reason: str | None = None,
) -> None:
    """Record one declared-disposition exclusion (NOT a deactivation).

    Separate counter and separate reason token on purpose: the excluded
    row can be ACTIVE, so counting it as "deactivated" would mislabel a
    healthy row as a retired one. Never raises.
    """
    _record(
        SKILL_INJECTION_DECLARATION_EXCLUDED_TOTAL,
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


def get_declaration_excluded_total() -> int:
    """Current declared-disposition exclusion total (test/observability read)."""
    with _lock:
        return _total_declaration_excluded


def reset_declaration_excluded_total() -> None:
    """Zero the declaration-excluded counter. Test-scoped helper."""
    global _total_declaration_excluded
    with _lock:
        _total_declaration_excluded = 0

# ─── P6 — THE AUTO-LOAD DROP (F4) ────────────────────────────────
#
# The P6 auto-load render boundary (:mod:`daemon.services.context_messages`)
# DROPS rows: a typed refusal from the S1 resolver, or a row that carries
# no renderable body.  Fail-closed stays fail-closed; this counter makes
# the drop VISIBLE (one event, one count — the non-servable TRIPWIRE drop
# is counted by :func:`record_deactivated_served` and is NOT counted here).

#: An auto-load row was DROPPED at the P6 render boundary — the agent
#: did NOT receive that skill.
AUTO_LOAD_DROPPED_TOTAL: str = "skill_autoload_dropped_total"

_auto_load_dropped_total: int = 0
_auto_load_dropped_by_reason: dict[str, int] = {}


def record_auto_load_dropped(
    *,
    skill_name: str | None = None,
    scope: str | None = None,
    reason: str | None = None,
    detail: str | None = None,
) -> None:
    """Record one auto-load row dropped at the P6 render boundary.

    The body was NOT rendered (fail-closed).  Whole-body guarded —
    observability must never break message assembly.  Never raises.
    The drop-site WARNING (the operator-visible F4 line) is emitted by
    the caller; this entry point owns the COUNT and the sink fan-out.
    """
    global _auto_load_dropped_total
    try:
        token = str(reason or "auto_load_refused_by_head_selection")
        with _lock:
            _auto_load_dropped_total += 1
            _auto_load_dropped_by_reason[token] = (
                _auto_load_dropped_by_reason.get(token, 0) + 1
            )
            new_total = _auto_load_dropped_total
        logger.info(
            "%s=%d skill_name=%s scope=%s reason=%s",
            AUTO_LOAD_DROPPED_TOTAL,
            new_total,
            skill_name or "-",
            scope or "-",
            token,
        )
        sink = _sink
        if sink is not None:
            try:
                sink(
                    {
                        "metric": AUTO_LOAD_DROPPED_TOTAL,
                        "value": 1,
                        "total": new_total,
                        "skill_name": skill_name,
                        "scope": scope,
                        "reason": token,
                        "detail": detail,
                    }
                )
            except Exception:  # pragma: no cover — sink must not break caller
                pass
    except Exception as e:  # pragma: no cover — observability never breaks
        logger.debug(
            "skill-injection servability counter failed (non-fatal): %s", e
        )


def get_auto_load_dropped_total() -> int:
    """Current P6 auto-load drop total (test/observability read)."""
    with _lock:
        return _auto_load_dropped_total


def get_auto_load_dropped_by_reason() -> dict[str, int]:
    """The per-reason breakdown of the P6 auto-load drops."""
    with _lock:
        return dict(_auto_load_dropped_by_reason)


def reset_auto_load_dropped_total() -> None:
    """Zero the P6 auto-load drop counters (test seam)."""
    global _auto_load_dropped_total
    with _lock:
        _auto_load_dropped_total = 0
        _auto_load_dropped_by_reason.clear()
