"""DD8 — the shared bounded-backoff helper for the satellites roll (DD3).

PURE module: no systemd, no DB, no ``/proc`` reads — only arithmetic and an
injectable clock. Consumed by the ensure's in-roll retry loop (DD3) and, in
the next phase, by the re-ensure monitor (DD9), so both loops inherit ONE
exponential schedule with ONE set of caps and cannot drift apart.

Shape (DD8 / plan §4):

* :class:`RollRetryParams` — the frozen knob bundle
  (``max_attempts`` / ``base_delay_s`` / ``factor`` / ``per_wait_cap_s`` /
  ``total_cap_s``). Production values come from
  ``config.services.satellites_roll_retry_*``
  (``ENSEMBLE_SATELLITES_ROLL_RETRY_*``); the plan defaults live here as the
  dataclass defaults so the CLI and the unit tests need no config object.
* :class:`BoundedBackoff` — the schedule itself: successive ``next_wait()``
  calls yield ``base * factor**n`` capped at ``per_wait_cap_s`` and at
  ``total_cap_s`` CUMULATIVE (accounted via :meth:`record_wait`). A ``None``
  return means the budget is spent — the caller must stop retrying.

The schedule bounds WAITS only; the CALLER counts start attempts against
``RollRetryParams.max_attempts`` (a retry that needs no wait — the collider
already unloaded — consumes an attempt but no wait budget).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

__all__ = ["RollRetryParams", "BoundedBackoff"]


@dataclass(frozen=True)
class RollRetryParams:
    """The DD3 retry knob bundle (plan §4 defaults; config §4 wires the envs)."""

    #: Total START attempts (the first attempt included — ``1`` = no retry).
    max_attempts: int = 6
    #: First wait (seconds) before the second attempt.
    base_delay_s: float = 0.5
    #: Wait growth factor (exponential).
    factor: float = 2.0
    #: Per-wait ceiling (seconds).
    per_wait_cap_s: float = 5.0
    #: Cumulative wait ceiling (seconds) across ALL waits of one collision.
    total_cap_s: float = 20.0

    @classmethod
    def from_mapping(cls, mapping: Optional[dict]) -> "RollRetryParams":
        """Build from a config-like mapping (missing keys ⇒ plan defaults).

        Tolerant: a ``None`` mapping or a malformed value yields the
        defaults — a bad config object must never wedge the roll.
        """
        if not mapping:
            return cls()
        try:
            return cls(
                max_attempts=int(mapping.get("max_attempts", cls.max_attempts)),
                base_delay_s=float(mapping.get("base_delay_s", cls.base_delay_s)),
                factor=float(mapping.get("factor", cls.factor)),
                per_wait_cap_s=float(
                    mapping.get("per_wait_cap_s", cls.per_wait_cap_s)
                ),
                total_cap_s=float(mapping.get("total_cap_s", cls.total_cap_s)),
            )
        except (TypeError, ValueError):
            return cls()


class BoundedBackoff:
    """Exponential wait schedule with per-wait AND cumulative caps.

    Injectable ``clock`` (default ``time.monotonic``) keeps the schedule
    deterministic under the tests' timer doubles. One instance per collision
    (single-use); it is NOT thread-safe (one loop owns it).
    """

    def __init__(
        self,
        params: RollRetryParams,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.params = params
        self._clock = clock
        self._waited_total = 0.0
        self._granted = 0

    def next_wait(self) -> Optional[float]:
        """The next wait (seconds), or ``None`` when the schedule is spent.

        ``None`` means no wait remains under the caps — the caller must stop
        retrying (the DD3 ``exhausted`` terminal). A returned wait is capped
        per-wait AND trimmed to the remaining cumulative budget, so sleeping
        exactly the returned value can never breach ``total_cap_s``. Calling
        :meth:`next_wait` repeatedly without recording does not spend the
        budget (grant ≠ consume).
        """
        remaining_total = float(self.params.total_cap_s) - self._waited_total
        if remaining_total <= 0:
            return None
        raw = float(self.params.base_delay_s) * (
            float(self.params.factor) ** self.waits_granted
        )
        capped = min(raw, max(0.0, float(self.params.per_wait_cap_s)))
        return min(capped, remaining_total)

    def record_wait(self, actual_s: float) -> None:
        """Account for a wait the caller actually performed.

        Always call this after sleeping — with the granted value from
        :meth:`next_wait`, or the ACTUAL duration when the caller clipped it
        (e.g. by its own deadline) — so the cumulative cap stays honest.
        Negative / non-numeric input is ignored (never raises).
        """
        try:
            actual = max(0.0, float(actual_s))
        except (TypeError, ValueError):
            return
        self._waited_total += actual

    @property
    def waits_granted(self) -> int:
        """How many waits were granted so far (drives the exponent)."""
        return self._granted

    @property
    def waited_total_s(self) -> float:
        """Cumulative wait seconds actually recorded."""
        return round(self._waited_total, 6)

    def grant(self) -> Optional[float]:
        """Grant + count the next wait in one call.

        Convenience for callers that always sleep the granted value: bumps
        the exponent counter, returns the capped wait (or ``None`` when the
        cumulative budget is spent). The budget itself is consumed only by
        :meth:`record_wait`.
        """
        wait = self.next_wait()
        if wait is not None:
            self._granted += 1
        return wait
