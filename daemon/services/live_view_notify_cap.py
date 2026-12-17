"""THE PER-VIEW NOTIFY CAP — a rolling window counted from the lane's own rows.

WHAT THIS IS
------------
The interactive write lane's ``/notify`` (and ``/commit``'s auto-signal)
reach the creator's queue through the shared message lane, so an
anonymous viewer can otherwise flood that queue at machine speed. The
cap bounds the number of notify-lane SIGNALS per VIEW inside a rolling
window.

THE LEDGER IS DERIVED, NOT NEW (2026-12-17 ruling)
---------------------------------------------------
The count is taken from the durable notify-lane rows themselves: the
``job_queue_items`` rows whose ``idempotency_key`` carries the
view-scoped notify prefix (``qa-notify:{view_id}:`` — the key the
interactive router builds, ``daemon/routers/live_view_interactive.py``)
and whose ``created_at`` falls inside the window.

⇒ NO new table, NO schema change, NO migration: the lane's own rows ARE
the ledger. The window is TRUE ROLLING (the count is taken against the
current instant, not against a fixed bucket that resets on a boundary).

THE PREFIX IS NOTIFY-ONLY AND VIEW-SCOPED
------------------------------------------
``qa-notify:{view_id}:`` is produced by exactly ONE **module** —
``daemon/routers/live_view_interactive.py`` — at exactly TWO call
sites: the ``/notify`` signal and the ``/commit`` auto-signal (both
build the key at the ``_enqueue_creator_job`` call, and both are
notify-lane signals for the SAME ``view_id``). So the count can never
pick up an unrelated message job, and two different views can never
share a budget (the view id is embedded verbatim between the prefix and
the trailing ``:``).

THE CAP'S SCOPE — A VIEWER-FLOOD BOUND, NOT AN AGENT-RATE LIMIT
----------------------------------------------------------------
The cap counts the interactive ROUTER's two call sites (above). The
agent-facing QA tool's ``view_qa_notify`` (``daemon/tools/live_view_qa.py``)
enqueues with the SAME origin string (``live-view-interactive``) but
carries NO ``qa-notify:`` idempotency key ⇒ its signals are neither
counted nor capped. That is deliberate: the cap bounds an ANONYMOUS
viewer's flood of the creator's queue (the write-token lane), not an
agent's own notify rate. The tool's origin constant is NOT changed here —
that would be a behaviour change on an agent-facing surface, outside this
ruling; the boundary is DISCLOSED instead.

COST BOUND
----------
Per accepted notify: the JobItem the lane writes anyway, ONE SELECT
(safety ceiling 1000 rows — the count is then filtered in Python so it
agrees with ``_parse_created_at``'s tolerant parser), and the window
evaluation. NO extra table and NO extra write. The filter is applied in
Python (not in SQL) so a non-conforming ``created_at`` row is excluded
from BOTH the count AND the oldest, and is flagged — it cannot silently
make the cap bite without a ``Retry-After`` (when capped and the oldest
is unknown, ``Retry-After = window_seconds``).

THE ORDERING CONTRACT
---------------------
The cap is checked AFTER the dedup short-circuit and BEFORE any write:
a repeat with the same ``answer_set_hash`` costs nothing and never burns
budget, and a capped notify writes NOTHING (no MessageQueue row, no Task
row, no JobItem row).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

#: The idempotency-key family marker the interactive router uses for its
#: notify-lane signals (``qa-notify:{view_id}:{answer_set_hash}``).
NOTIFY_IDEMPOTENCY_PREFIX = "qa-notify:"

#: The refusal reason the capped notify answers with (the lane's closed
#: error vocabulary grows a 429 row; the body stays honest).
NOTIFY_CAP_REFUSAL_REASON = "notify_rate_limited"


def notify_idempotency_prefix(view_id: str) -> str:
    """The view-scoped notify key prefix (``qa-notify:{view_id}:``)."""
    return f"{NOTIFY_IDEMPOTENCY_PREFIX}{view_id}:"


@dataclass(frozen=True)
class NotifyCapDecision:
    """The cap's verdict for one view.

    ``allowed`` — the signal may proceed.
    ``count`` — the notify-lane signals already inside the window.
    ``limit`` — the cap (M).
    ``window_seconds`` — the rolling window the count was taken inside.
    ``retry_after_seconds`` — the honest wait until the oldest counted
    signal leaves the window (0 when the cap is not the blocker).
    ``reason`` — ``"ok"`` / ``"cap_disabled"`` / ``"notify_rate_limited"``.
    """

    allowed: bool
    count: int
    limit: int
    window_seconds: int
    retry_after_seconds: int
    reason: str

    @property
    def capped(self) -> bool:
        return self.reason == NOTIFY_CAP_REFUSAL_REASON


def _parse_created_at(value: Any) -> datetime | None:
    """Parse a stored ``created_at`` stamp (ISO-8601 TEXT) into a datetime."""
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def count_notify_signals_in_window(
    engine: Any,
    view_id: str,
    window_seconds: int,
    *,
    now: datetime | None = None,
) -> tuple[int, datetime | None]:
    """COUNT this view's notify-lane signals inside the rolling window.

    Returns ``(count, oldest_created_at)`` — the oldest counted signal is
    what the honest ``Retry-After`` is computed from.

    THE WINDOW IS APPLIED IN PYTHON, NOT IN SQL: the ``created_at`` column
    is ISO-8601 TEXT, and the (tolerant) ``_parse_created_at`` parser
    (which normalises a naive stamp to UTC) is the single source of
    truth for what "inside the window" means. Comparing the raw TEXT in
    SQL would silently disagree with the parser on a non-conforming row
    (the reviewer's MAJOR-1-adjacent finding: one malformed row would be
    excluded from the count while making ``oldest`` None, so the cap
    would bite with ``retry_after_seconds: 0``).

    The ``JobItem`` model is imported LAZILY (the module-scope import
    weight of the public surface's service graph stays unchanged).

    The query carries a ``.limit(1000)`` safety ceiling so it never
    materialises the whole history for a hot view; the count is then
    filtered in Python (below) so it agrees with ``_parse_created_at``.
    A non-conforming ``created_at`` row is excluded from BOTH the count
    AND the oldest, and is flagged (it cannot silently make the cap bite
    without a ``Retry-After``).
    """
    from sqlalchemy import func
    from sqlmodel import select

    from daemon.repositories.job_queue.models import JobItem

    instant = now or datetime.now(timezone.utc)
    since = instant - timedelta(seconds=window_seconds)
    prefix = notify_idempotency_prefix(view_id)
    # Escape the LIKE metacharacters (cheap — the view id is 128-bit hex,
    # but a LIKE injection must never be possible).
    escaped_prefix = (
        prefix.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    with engine.connect() as conn:
        rows = conn.execute(
            select(JobItem.idempotency_key, JobItem.created_at).where(
                JobItem.idempotency_key.like(
                    f"{escaped_prefix}%", escape="\\"
                ),
                JobItem.deleted_at.is_(None),
            ).order_by(JobItem.created_at.desc()).limit(1000)
        ).all()
    if len(rows) >= 1000:
        logger.warning(
            "[LiveViewNotifyCap] notify-lane history for view %s hit the "
            "1000-row safety ceiling — cap count may be a (conservative) "
            "undercount; oldest in-window rows may have been truncated",
            view_id[:8],
        )
    non_conforming = 0
    in_window: list[datetime] = []
    for _key, created_at in rows:
        parsed = _parse_created_at(created_at)
        if parsed is None:
            non_conforming += 1
            continue
        if parsed >= since:
            in_window.append(parsed)
    if non_conforming:
        logger.warning(
            "[LiveViewNotifyCap] %d notify-lane row(s) for view %s had a "
            "non-conforming created_at and were excluded from the cap count",
            non_conforming,
            view_id[:8],
        )
    count = len(in_window)
    oldest = min(in_window) if in_window else None
    return count, oldest


def evaluate_notify_cap(
    engine: Any,
    view_id: str,
    *,
    enabled: bool = True,
    max_per_hour: int = 5,
    window_seconds: int = 3600,
    now: datetime | None = None,
) -> NotifyCapDecision:
    """The cap's verdict for one view (the derived-rolling-count path).

    ``enabled=False`` short-circuits to an ALLOWED decision with
    ``reason="cap_disabled"`` — the kill-switch posture (the notify lane
    behaves exactly as it did before the cap landed).

    A read failure degrades to ALLOWED with ``reason="cap_read_failed"``:
    the cap is a FLOOD bound, not a correctness gate, and the lane's own
    per-client token bucket (``JOB_RATE_LIMIT_CAPACITY``) still bounds
    the request rate. Failing CLOSED here would turn a DB hiccup into a
    total outage of the notify lane.
    """
    instant = now or datetime.now(timezone.utc)
    limit = max(1, int(max_per_hour))
    window = max(1, int(window_seconds))
    if not enabled:
        return NotifyCapDecision(
            allowed=True,
            count=0,
            limit=limit,
            window_seconds=window,
            retry_after_seconds=0,
            reason="cap_disabled",
        )
    try:
        count, oldest = count_notify_signals_in_window(
            engine, view_id, window, now=instant
        )
    except Exception as exc:  # noqa: BLE001 — the cap is a flood bound
        # TYPE only: the count's LIKE binds the full view id, so a
        # StatementError's text can echo it back.
        logger.warning(
            "[LiveViewNotifyCap] notify-cap read failed for view %s: %s",
            view_id[:8],
            type(exc).__name__,
        )
        return NotifyCapDecision(
            allowed=True,
            count=0,
            limit=limit,
            window_seconds=window,
            retry_after_seconds=0,
            reason="cap_read_failed",
        )
    if count < limit:
        return NotifyCapDecision(
            allowed=True,
            count=count,
            limit=limit,
            window_seconds=window,
            retry_after_seconds=0,
            reason="ok",
        )
    retry_after = 0
    if oldest is not None:
        delta = (oldest + timedelta(seconds=window) - instant).total_seconds()
        retry_after = max(1, int(delta // 1) + 1)
    elif count >= limit:
        # oldest unknown (non-conforming rows, or a read that returned
        # no parseable timestamp) — be honest: wait a full window.
        retry_after = window
    return NotifyCapDecision(
        allowed=False,
        count=count,
        limit=limit,
        window_seconds=window,
        retry_after_seconds=retry_after,
        reason=NOTIFY_CAP_REFUSAL_REASON,
    )


__all__ = [
    "NOTIFY_CAP_REFUSAL_REASON",
    "NOTIFY_IDEMPOTENCY_PREFIX",
    "NotifyCapDecision",
    "count_notify_signals_in_window",
    "evaluate_notify_cap",
    "notify_idempotency_prefix",
]
