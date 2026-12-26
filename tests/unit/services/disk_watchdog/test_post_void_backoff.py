"""C3 review (post-void backoff on the dispatch-FAILURE path).

The defect: a dispatch whose ENQUEUE FAILS (degraded queue) settled by
voiding the anchor + re-arming the token with NO backoff — and the
settle-alert key embedded the (fresh-per-attempt) anchor id, so
``_alert_once`` could never dedupe: a degraded queue re-dispatched EVERY
tick (~60 s, 10 s floor) with ~1-2 CRITICAL alerts per tick.

The fix (``actuation._apply_post_void_backoff`` + the anchor-independent
settle key):
* the failure/phantom settle paths write the SAME K2 backoff row the
  service's lane-outcome path writes (``storage.set_backoff`` +
  ``POST_VOID_BACKOFF_S``), so ``Fences.pre_dispatch`` refuses retries
  for the window;
* the settle key is (action, error_class, population) — anchor
  INDEPENDENT — so repeated failures alert once per dedupe window.

The bounds below are ASSERTED EXPLICITLY (the pin): a persistently
failing dispatch over N ticks produces a BOUNDED number of dispatch
attempts and alerts, and a retry is admissible again after the backoff
expires.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from daemon.services.disk_watchdog import storage
from daemon.services.disk_watchdog.actuation import Actuator
from daemon.services.disk_watchdog.alerts import Alerter
from daemon.services.disk_watchdog.evaluator import KIND_DISK_CLEANUP
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import Fences, POST_VOID_BACKOFF_S
from daemon.services.disk_watchdog.sampler import DiskSampler
from daemon.services.disk_watchdog.service import DiskWatchdogService

from .conftest import (
    FakeManager,
    FakeRoomService,
    make_sample,
    watchdog_config,
)

TICKS = 6


class _FailingEnqueue:
    """The degraded-queue shape: EVERY enqueue raises."""

    def __init__(self) -> None:
        self.calls = 0

    async def enqueue(self, **_kw):
        self.calls += 1
        raise RuntimeError("queue degraded (test)")


def _cfg():
    return watchdog_config()


def _sustained(ev: Evaluator):
    return ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )


def _service(engine, *, queue, clock):
    """The service wiring with a CLOCK-CONTROLLED fences + a raw alert
    collector on the alerter (so the SERVICE-level ``_alert_once``
    dedupe is the layer under test, not the raw emitter)."""
    cfg = _cfg()
    manager = FakeManager(job_service=queue, room_service=FakeRoomService())
    ev = Evaluator(cfg)
    fences = Fences(engine, cfg, clock=lambda: clock["t"])
    svc = DiskWatchdogService(
        manager=manager,
        engine=engine,
        config=cfg,
        sampler=DiskSampler(engine=engine, mount=cfg.mount, interval_s=60.0),
        evaluator=ev,
        fences=fences,
        actuator=Actuator(
            engine,
            cfg,
            evaluator=ev,
            fences=fences,
            job_queue_service_provider=lambda: queue,
            agent_exists=lambda _a: True,
            skill_head_guard_required=False,
        ),
        alerter=Alerter(engine, manager=manager),
        ensure_backstop=False,
        skill_head_guard_required=False,
    )
    emits: list[dict] = []

    async def _collect(**kw):
        emits.append(kw)

    svc.alerter.emit = _collect  # type: ignore[method-assign]
    svc.actuator._alert_emitter = svc._emit_dispatch_receipt
    return svc, ev, fences, emits


async def _settle_settled():
    await asyncio.sleep(0.05)


@pytest.mark.usefixtures("gauge_roster_isolated", "clean_service_handle")
@pytest.mark.asyncio
async def test_failing_dispatch_attempts_and_alerts_are_bounded(engine):
    """A persistently failing dispatch over N ticks: BOUNDED attempts
    (1 per backoff window), BOUNDED alerts, and the retry is ADMISSIBLE
    again once the backoff expires."""
    queue = _FailingEnqueue()
    clock = {"t": time.time()}
    svc, ev, fences, emits = _service(engine, queue=queue, clock=clock)

    for tick in range(TICKS):
        verdict = _sustained(ev)
        assert verdict.sustained and verdict.config_valid
        await svc.follow_through(verdict, reason=f"tick {tick}")
        await _settle_settled()

    # THE BOUND (asserted explicitly): the backoff row written by the
    # FIRST failure makes every subsequent tick's pre_dispatch refuse —
    # exactly ONE enqueue attempt over N ticks, not N.
    assert queue.calls == 1, (
        f"a failing dispatch re-dispatched {queue.calls} times over "
        f"{TICKS} ticks — the post-void backoff did not bound it"
    )
    until = storage.backoff_until(engine, fences.population())
    assert until, "the failure settle wrote NO backoff row"
    # THE ALERT BOUND: 1 settle alert + 1 dispatch_refused (tick 0)
    # + 1 fence_refusal (tick 1) — the settle key is anchor-independent,
    # so ticks 2..N dedupe (the pre-fix shape re-alerted EVERY tick).
    assert len(emits) == 3, (
        f"expected 3 bounded alert emissions over {TICKS} ticks, got "
        f"{len(emits)}: {[e.get('text', '')[:60] for e in emits]}"
    )
    settle = [e for e in emits if "dispatch FAILED" in str(e.get("text", ""))]
    assert len(settle) == 1 and settle[0]["payload"].get(
        "error_class"
    ) == "RuntimeError", emits

    # AFTER THE BACKOFF EXPIRES: the retry is admissible again — the
    # token re-arms (a fresh mint) and the dispatch is attempted a
    # SECOND time (still failing → the backoff is re-written).
    clock["t"] = clock["t"] + POST_VOID_BACKOFF_S + 1.0
    verdict = _sustained(ev)
    outcome = await svc.follow_through(verdict, reason="after expiry")
    await _settle_settled()
    assert outcome.get("refused") and "dispatch failed" in str(
        outcome.get("refused", "")
    ), outcome
    assert queue.calls == 2, "the retry after expiry never re-attempted"
    until2 = storage.backoff_until(engine, fences.population())
    assert until2 and until2 > until, "the second failure wrote no NEW backoff"


@pytest.mark.usefixtures("gauge_roster_isolated", "clean_service_handle")
@pytest.mark.asyncio
async def test_settle_alert_key_dedupes_across_fresh_anchors(engine):
    """The settle key is ANCHOR-INDEPENDENT: three failed attempts (three
    DIFFERENT anchor ids, same failure class) dedupe to ONE alert inside
    the window; a DIFFERENT failure class still owns its own slot."""
    queue = _FailingEnqueue()
    clock = {"t": time.time()}
    svc, ev, fences, emits = _service(engine, queue=queue, clock=clock)
    act = svc.actuator

    for anchor_id in (7, 8, 9):
        act._emit_settle_alert(
            severity="caution",
            text=(
                "disk watchdog dispatch FAILED (RuntimeError: queue) — "
                f"anchor {anchor_id}"
            ),
            payload={
                "anchor_id": anchor_id,
                "error": "RuntimeError: queue",
                "error_class": "RuntimeError",
                "action": "compensated",
            },
        )
    await _settle_settled()
    keys = [tuple(e["payload"]["alert_key"]) for e in emits]
    assert keys == [
        ("settle", "compensated", "RuntimeError", fences.population())
    ], keys

    act._emit_settle_alert(
        severity="caution",
        text="disk watchdog dispatch FAILED (ValueError: other)",
        payload={
            "anchor_id": 10,
            "error": "ValueError: other",
            "error_class": "ValueError",
            "action": "compensated",
        },
    )
    await _settle_settled()
    keys = [tuple(e["payload"]["alert_key"]) for e in emits]
    assert keys == [
        ("settle", "compensated", "RuntimeError", fences.population()),
        ("settle", "compensated", "ValueError", fences.population()),
    ], keys
    assert all("anchor" not in k for k in keys), keys


@pytest.mark.usefixtures("gauge_roster_isolated", "clean_service_handle")
@pytest.mark.asyncio
async def test_cancelled_before_entry_writes_no_backoff(engine):
    """The cancel-BEFORE-entry compensation is a CLEAN retry (provably
    no job) — it must NOT write a backoff row (the D1b contract)."""
    queue = _FailingEnqueue()
    clock = {"t": time.time()}
    svc, ev, fences, emits = _service(engine, queue=queue, clock=clock)
    act = svc.actuator
    verdict = _sustained(ev)
    anchor_id = fences.record_anchor(KIND_DISK_CLEANUP, "")
    assert (
        ev.consume_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is True
    )

    fut = asyncio.get_running_loop().create_future()
    fut.cancel()
    act._settle_dispatch_by_outcome(
        fut,
        anchor_id=anchor_id,
        verdict=verdict,
        entered=False,
        settlement={"settled": False, "compensated": False},
        agent_id="ari",
        kind=KIND_DISK_CLEANUP,
        reason="test",
        requester=None,
    )
    await _settle_settled()

    assert storage.backoff_until(engine, fences.population()) is None, (
        "a cancelled-before-entry dispatch must not bar the clean retry"
    )
    assert storage.latest_anchor(engine, fences.population()) is None, (
        "the compensation must still void the provably-jobless anchor"
    )
