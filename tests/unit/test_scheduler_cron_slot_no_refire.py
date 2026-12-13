"""Regression: exactly ONE fire per nominal cron slot (cron slot anchor).

Drives the REAL ``SchedulerAdapter._run_schedule`` (not a re-implementation)
with a scripted wall clock + an early-waking (monotonic) sleep so that the
loop wakes BEFORE the nominal wall-clock slot, mirroring the live evidence
(fire at 07:59:59 while the slot is 08:00:00).

Acceptance criterion (pinned exactly): the recorded fire ``next_trigger``
sequence equals the nominal slots IN ORDER -- one fire per slot, no
duplicates, no skipped slots, no extra fires -- across THREE nominal slots
(08:00, 08:01, 08:02 of the every-minute cron).  The two instance modes
(new_instance, reuse_instance) are separate parametrized cases so each
reports its own pass/fail.
"""
from __future__ import annotations

import asyncio
from collections import Counter
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from tests.conftest import make_config

import daemon.sources.adapters.scheduler as scheduler_module
from daemon.sources.adapters.scheduler import SchedulerAdapter


UTC = timezone.utc

# Nominal slots of the every-minute cron (``* * * * *``) following the
# 07:59:00 scripted start.  The anchor must yield EXACTLY this ordered
# sequence: a skipped slot, a same-slot duplicate, or a spurious fire at a
# distinct instant all fail the exact-sequence assertion below.
EXPECTED_SLOTS = [
    datetime(2026, 12, 13, 8, 0, 0, tzinfo=UTC),
    datetime(2026, 12, 13, 8, 1, 0, tzinfo=UTC),
    datetime(2026, 12, 13, 8, 2, 0, tzinfo=UTC),
]


class _ScriptedClock(datetime):
    """``datetime`` subclass with a scripted ``now()`` sequence.

    Mimics a host whose monotonic sleep wakes ~20 ppm early: the wall
    clock is still BEFORE the nominal slot when the loop re-derives the
    next trigger.
    """
    _values: list = []
    _idx: int = 0

    @classmethod
    def reset(cls, values):
        cls._values = list(values)
        cls._idx = 0

    @classmethod
    def now(cls, tz=None):
        if cls._idx < len(cls._values):
            v = cls._values[cls._idx]
            cls._idx += 1
        else:
            v = cls._values[-1]
            cls._idx += 1
        if tz is not None:
            if v.tzinfo is None:
                return v.replace(tzinfo=tz)
            return v.astimezone(tz)
        return v


def _make_adapter(source_id, instance_mode):
    config = make_config(source_id, {
        "schedule": "* * * * *",
        "timezone": "UTC",
        "agent": "./agents/developer",
        "message": "x",
        "instance_mode": instance_mode,
    })
    return SchedulerAdapter(config, AsyncMock())


@pytest.mark.asyncio
@pytest.mark.parametrize("instance_mode", ["new_instance", "reuse_instance"])
async def test_one_fire_per_nominal_cron_slot_sequence(instance_mode, monkeypatch):
    monkeypatch.setattr(scheduler_module, "SCHEDULER_ERROR_RETRY_S", 0.0)

    class _AsyncioProxy:
        def __getattr__(self, name):
            return getattr(asyncio, name)

        async def wait_for(self, awaitable, timeout=None):
            try:
                awaitable.close()
            except Exception:
                pass
            if _state["stop_event"] is not None and _state["stop_event"].is_set():
                return None
            # Early-wake polarity: the (monotonic) wait times out while the
            # scripted wall clock is still BEFORE the nominal slot.
            raise asyncio.TimeoutError()

    _state = {"stop_event": None}
    monkeypatch.setattr(scheduler_module, "asyncio", _AsyncioProxy())

    src = f"cron-slot-{instance_mode}"
    adapter = _make_adapter(src, instance_mode)
    monkeypatch.setattr(scheduler_module, "datetime", _ScriptedClock)

    # Wrap _get_next_trigger_time to stash the slot it returns.
    orig_gntt = adapter._get_next_trigger_time

    def _wrapped(self=adapter):
        t = orig_gntt()
        self._current_trigger = t
        return t

    adapter._get_next_trigger_time = _wrapped  # type: ignore[assignment]

    fires: list = []

    async def _emit(self=adapter):
        slot = getattr(self, "_current_trigger", None)
        fires.append(slot)
        if len(fires) >= len(EXPECTED_SLOTS):
            self._stop_event.set()

    adapter._emit_scheduled_message = _emit  # type: ignore[assignment]

    _state["stop_event"] = adapter._stop_event

    # Scripted wall clock -- the loop consumes TWO now() calls per
    # iteration (one inside _get_next_trigger_time, one in the loop body),
    # so each nominal slot is traversed by a pair:
    #   iter 1: 07:59:00, 07:59:00  -> derives + fires slot 08:00
    #   iter 2: 07:59:59, 07:59:59  -> EARLY WAKE: `now` is still before
    #          the just-fired 08:00 slot; only the anchor advance can
    #          prevent re-deriving 08:00 instead of 08:01.
    #   iter 3: 08:00:59, 08:00:59  -> same early-wake shape for 08:02.
    #   final pair: 08:02:30 past all slots -- defensive drain only (the
    #   emit stub sets the stop event after the 3rd fire, so the loop
    #   exits at the top of iter 4 without consuming it).
    t0 = datetime(2026, 12, 13, 7, 59, 0, tzinfo=UTC)
    t_early = datetime(2026, 12, 13, 7, 59, 59, tzinfo=UTC)
    t_early2 = datetime(2026, 12, 13, 8, 0, 59, tzinfo=UTC)
    t_late = datetime(2026, 12, 13, 8, 2, 30, tzinfo=UTC)
    _ScriptedClock.reset([t0, t0, t_early, t_early, t_early2, t_early2, t_late, t_late])

    await adapter._run_schedule()

    # Acceptance criterion: exactly ONE fire per nominal slot, in order,
    # no skipped slot, no extra fire -- recorded_slots == [slot_0, slot_1,
    # slot_2] (hence len(fires) == 3).  The duplicate diagnostic
    # (per-slot counts + full fire list) rides every failure message.
    counts = Counter(fires)
    dupes = {s: c for s, c in counts.items() if c > 1}
    diagnostic = (
        f"{instance_mode}: recorded fire slots={fires!r} "
        f"(len={len(fires)}, expected {len(EXPECTED_SLOTS)}), "
        f"per-slot counts={dict(counts)}"
    )
    assert not dupes, (
        f"{instance_mode}: duplicate fires in one slot: {dupes}; {diagnostic}"
    )
    assert fires == EXPECTED_SLOTS, (
        f"{instance_mode}: expected exactly one fire per nominal slot in "
        f"order {EXPECTED_SLOTS!r} (skipped slot / extra fire); {diagnostic}"
    )
