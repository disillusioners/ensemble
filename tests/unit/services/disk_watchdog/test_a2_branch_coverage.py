"""A2 — branch coverage for three previously untested branches.

1. S1 ``_maybe_prune_samples`` — the ``tick_count % 1440 == 0`` cadence
   (old samples pruned at the cadence tick; recent ones kept; NOTHING
   pruned off-cadence).
2. ``_hand_off`` BOUND-LOOP branch — exercised from a foreign thread
   (the production sampler path) AND from the loop's own thread. The
   latter is the fix-round-3 self-deadlock guard: pre-fix,
   ``future.result()`` on the loop thread blocked the loop for
   ``FOLLOW_THROUGH_TIMEOUT_S`` (60 s) and the coroutine could not run.
3. The backstop LABEL-SQUATTER branch — a LIVE non-backstop row owning
   ``BACKSTOP_LABEL`` is reported (never adopted); the backstop mints as
   ``BACKSTOP_LABEL + '-system'`` and identity stays the config
   ``system_key`` (second ensure adopts — no duplicate, no name squat).
"""

from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.service import (
    BACKSTOP_LABEL,
    BACKSTOP_SYSTEM_KEY,
    SAMPLE_PRUNE_EVERY_TICKS,
    SAMPLE_RETENTION_DAYS,
    DiskWatchdogService,
)

from .conftest import FakeManager
from .test_backstop import _Repo, _service


def _cfg() -> WatchdogConfig:
    return WatchdogConfig(
        mount="/",
        cap_ratio=0.91,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        valid=True,
        invalid_reason="",
    )


def _bare_service(engine, *, tick_count: int) -> DiskWatchdogService:
    """A service with a stub sampler (no thread started) — branches only."""
    return DiskWatchdogService(
        manager=FakeManager(),
        engine=engine,
        config=_cfg(),
        ensure_backstop=False,
        sampler=SimpleNamespace(tick_count=tick_count),
    )


# ── 1. S1 prune cadence ────────────────────────────────────────────────


def test_s1_prune_fires_only_on_the_cadence_tick(engine):
    """At tick 1440 the old (8 d) sample is pruned and the recent (1 h)
    one kept; at tick 1439 NOTHING is pruned."""
    from datetime import datetime, timedelta, timezone

    from daemon.models.disk_watchdog import DiskWatchdogSample
    from daemon.services.disk_watchdog import storage

    def _insert(ts: str) -> None:
        storage.insert_sample(
            engine,
            DiskWatchdogSample(
                mount="/",
                ts=ts,
                size_bytes=100_000_000_000,
                used_bytes=50_000_000_000,
                avail_bytes=50_000_000_000,
                used_ratio=0.5,
            ),
        )

    def _rows() -> list:
        with Session(engine) as session:
            return list(session.exec(select(DiskWatchdogSample)))

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    old_ts = (now - timedelta(days=SAMPLE_RETENTION_DAYS + 1)).isoformat()
    new_ts = (now - timedelta(hours=1)).isoformat()
    _insert(old_ts)
    _insert(new_ts)

    svc = _bare_service(engine, tick_count=SAMPLE_PRUNE_EVERY_TICKS - 1)
    svc._maybe_prune_samples()  # NOT the cadence tick
    assert len(_rows()) == 2, "prune fired off-cadence (tick 1439)"

    svc.sampler.tick_count = SAMPLE_PRUNE_EVERY_TICKS  # 1440 — fires
    svc._maybe_prune_samples()
    rows = _rows()
    assert len(rows) == 1, "cadence prune did not delete the old sample"
    assert rows[0].ts == new_ts, "prune deleted the RECENT sample"
    assert all(row.ts != old_ts for row in rows)


# ── 2. _hand_off on the BOUND loop (the self-deadlock case) ────────────


def test_hand_off_bound_loop_completes_without_self_deadlock(engine):
    """The bound-loop branch completes from a FOREIGN thread and from
    the loop's OWN thread (fix-round-3 guard). Pre-fix the loop-thread
    call blocked the loop for ``FOLLOW_THROUGH_TIMEOUT_S`` and the
    handed coroutine could never run — a bounded self-deadlock."""
    svc = _bare_service(engine, tick_count=0)
    seen: list[str] = []
    holder: dict = {}
    ready = threading.Event()

    def _loop_main() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        holder["loop"] = loop
        ready.set()
        loop.run_forever()
        loop.close()

    loop_thread = threading.Thread(target=_loop_main, name="a2-loop", daemon=True)
    loop_thread.start()
    try:
        assert ready.wait(5), "background loop never started"
        loop = holder["loop"]
        svc.loop = loop  # bind — the bound-loop branch

        # (A) handed from a FOREIGN thread — the production sampler path.
        async def _foreign() -> str:
            seen.append("foreign")
            return "foreign-result"

        caller = threading.Thread(
            target=svc._hand_off, args=(_foreign(),), daemon=True
        )
        caller.start()
        caller.join(timeout=5)
        assert not caller.is_alive(), "hand_off from a foreign thread hung"
        assert "foreign" in seen

        # (B) handed ON the loop's own thread — the self-deadlock case.
        async def _on_loop() -> str:
            seen.append("onloop")
            return "onloop-result"

        returned = threading.Event()

        def _invoke_on_loop() -> None:
            svc._hand_off(_on_loop())  # caller IS the loop thread
            returned.set()

        loop.call_soon_threadsafe(_invoke_on_loop)
        assert returned.wait(timeout=5), (
            "hand_off called ON the loop thread blocked the loop "
            "(self-deadlock) instead of scheduling the coroutine"
        )
        deadline = time.monotonic() + 5
        while "onloop" not in seen and time.monotonic() < deadline:
            time.sleep(0.01)
        assert "onloop" in seen, "scheduled coroutine never ran"
    finally:
        held = holder.get("loop")
        if held is not None:
            try:
                held.call_soon_threadsafe(held.stop)
            except RuntimeError:  # loop already closed
                pass
        loop_thread.join(timeout=5)


# ── 3. backstop label-squatter branch ──────────────────────────────────


@pytest.mark.asyncio
async def test_backstop_mints_distinct_label_under_squatter_by_system_key(
    engine,
):
    """A LIVE non-backstop row owning ``BACKSTOP_LABEL`` is REPORTED,
    never adopted: the backstop mints as ``BACKSTOP_LABEL + '-system'``,
    the squatter row is untouched, and identity remains the config
    ``system_key`` — a second ensure ADOPTS the minted row (no
    duplicate, no name-match squat)."""
    repo = _Repo(engine)
    squatter = repo.create_source_config(
        "scheduler",
        BACKSTOP_LABEL,
        {"foreign": True},
        None,
        True,
        True,
        None,
        False,  # NOT system_owned, no system_key
    )

    svc = _service(engine)
    first = await svc.ensure_backstop_schedule()
    assert first
    assert first != squatter.source_id

    rows = repo.list_source_configs()
    backstops = [
        row
        for row in rows
        if isinstance(row.config, dict)
        and row.config.get("system_key") == BACKSTOP_SYSTEM_KEY
    ]
    assert len(backstops) == 1, "backstop row missing or duplicated"
    minted = backstops[0]
    assert minted.source_id == first
    assert minted.name == BACKSTOP_LABEL + "-system"
    assert minted.system_owned is True

    squatter_row = [
        row for row in rows if row.source_id == squatter.source_id
    ][0]
    assert squatter_row.name == BACKSTOP_LABEL  # untouched, never adopted
    assert squatter_row.status != "cancelled"

    # Identity is the system key, not the name: the second ensure adopts.
    second = await svc.ensure_backstop_schedule()
    assert second == first
    rows_again = repo.list_source_configs()
    assert (
        len(
            [
                row
                for row in rows_again
                if isinstance(row.config, dict)
                and row.config.get("system_key") == BACKSTOP_SYSTEM_KEY
            ]
        )
        == 1
    )
    assert len([row for row in rows_again if row.name == BACKSTOP_LABEL]) == 1
