"""Watchdog wedge-ratchet + tick-observability pins (P2-9b): F2-D, F2-E.

Every pin drives a seam that EXISTS at base and asserts on a verdict or a
stats value (never on attribute existence). Collection-time provenance.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]

import daemon as _daemon  # noqa: E402

assert Path(_daemon.__file__).resolve().is_relative_to(_REPO_ROOT)

import daemon.services.waiting_children_watchdog as _wcw  # noqa: E402

assert Path(_wcw.__file__).resolve().is_relative_to(_REPO_ROOT)

print(f"IMPORT_PROVENANCE waiting_children_watchdog={_wcw.__file__} repo_root={_REPO_ROOT}")


def _call_holds(wd, parent, *, terminal="missing", wake="missing"):
    """Call _wedge_code_still_holds at BOTH trees. Base has no new kwargs;
    head accepts them. The fallback still drives the real method."""
    kw = dict(subjects={}, parents_with_children=set())
    if terminal != "missing" or wake != "missing":
        try:
            return wd._wedge_code_still_holds(
                parent, _wcw.WEDGE_REASON_NO_LIVE_CARRIER,
                parent_terminal=None if terminal == "missing" else terminal,
                wake_source_verdict=None if wake == "missing" else wake,
                **kw,
            )
        except TypeError:
            pass
    return wd._wedge_code_still_holds(
        parent, _wcw.WEDGE_REASON_NO_LIVE_CARRIER, **kw
    )


def _wd(*, repo=None, task_repo=None, manager=None, enabled=True):
    if manager is None:
        manager = MagicMock()
        manager._engine = None
        manager._task_repo = task_repo
    if repo is None:
        repo = MagicMock()
        repo.get = MagicMock(return_value=SimpleNamespace(status="waiting_children"))
    return _wcw.WaitingChildrenWatchdog(
        instance_repository=repo, manager=manager, enabled=enabled,
        task_repository=task_repo,
    )


def _carrier_repo(*, old, new):
    repo = MagicMock()
    repo.list_live_process_report_carriers_for_instance = MagicMock(return_value=old)
    repo.list_live_delivery_tasks_for_instance = MagicMock(return_value=new)
    return repo


# ── F2-D: ratchet ────────────────────────────────────────────────────────

def test_PIN_F2D_01():
    """Terminal parent clears the NO_LIVE_CARRIER code (base: holds True)."""
    repo = MagicMock()
    repo.get = MagicMock(return_value=SimpleNamespace(status="completed"))
    wd = _wd(repo=repo, task_repo=_carrier_repo(old=[], new=[]))
    assert _call_holds(wd, "p", terminal=True, wake=False) is False


def test_PIN_F2D_02():
    """A live delivery task clears the code (base PROCESS_REPORT-only
    carrier sees none ⇒ still holds True)."""
    wd = _wd(task_repo=_carrier_repo(old=[], new=["t"]))
    assert _call_holds(wd, "p", terminal=False, wake=False) is False


def test_PIN_F2D_03():
    """A legitimate wake source clears the code (base ignores wake source)."""
    wd = _wd(task_repo=_carrier_repo(old=[], new=[]))
    assert _call_holds(wd, "p", terminal=False, wake=True) is False


def test_PIN_F2D_04():
    """UNKNOWN wake-source verdict propagates (base has no such condition ⇒
    carrier True yields False)."""
    wd = _wd(task_repo=_carrier_repo(old=[], new=["t"]))
    assert _call_holds(wd, "p", terminal=False, wake=None) is None


def test_PIN_F2D_05(monkeypatch):
    """The ratchet precompute is GATED on the NO_LIVE_CARRIER stamp.

    A parent stamped with ONLY a NON-carrier code (``pending_watchers``)
    must NOT trigger the parent-terminal / wake-source precompute: the
    probes carry side effects (counters, warnings, ``evaluate_mission_live``
    DB reads) that no other stamped code consumes (phase2-plan P2-4
    bullet, review N4). The parent has LEFT the WC scan set (its own
    notice flipped it) while its episode stays stamped — exactly the B2
    reconciliation shape.
    """
    wd = _wedged_watchdog()
    wd._repo.list_waiting_children_parents = MagicMock(return_value=[])
    wd._wedge_notified["p"] = (_wcw.WEDGE_REASON_PENDING_WATCHERS,)
    probe_calls: list[str] = []
    _original = wd._has_legitimate_wake_source

    async def _counting(parent_id, **kwargs):
        probe_calls.append(parent_id)
        return await _original(parent_id, **kwargs)

    monkeypatch.setattr(wd, "_has_legitimate_wake_source", _counting)
    eval_calls: list[str] = []

    async def _counting_eval(**kwargs):
        eval_calls.append(kwargs.get("instance_id"))
        return SimpleNamespace(
            live=False, reason="neutral", error=False, timed_out=False,
        )

    monkeypatch.setattr(_wcw, "evaluate_mission_live", _counting_eval)
    import asyncio

    asyncio.new_event_loop().run_until_complete(wd.run_once())
    assert probe_calls == [], (
        "the wake-source precompute must NOT run for a parent stamped "
        f"with only a non-carrier code; got probe calls {probe_calls!r}"
    )
    assert eval_calls == [], (
        "evaluate_mission_live must NOT run for a parent stamped with "
        f"only a non-carrier code; got {eval_calls!r}"
    )


# ── F2-E: tick observability (observable stats, not attribute existence) ─

def test_PIN_F2E_01(monkeypatch, caplog):
    """A wedge-only tick (no hang notice, no errors) is LOGGED every tick
    with the wedge count and the lifetime counters (base: gate prints
    nothing)."""
    import asyncio as _a
    from unittest.mock import AsyncMock as _AsyncMock

    wd = _wd(enabled=True)
    wd._repo.list_waiting_children_parents = MagicMock(return_value=[])
    # Stop the loop after one tick.
    monkeypatch.setattr(
        _wcw.asyncio, "sleep",
        _AsyncMock(side_effect=_a.CancelledError),
    )
    with caplog.at_level("INFO", logger="daemon.services.waiting_children_watchdog"):
        _a.new_event_loop().run_until_complete(
            _wcw.run_waiting_children_watchdog_loop(wd, interval_seconds=1)
        )
    lines = [r.getMessage() for r in caplog.records if "tick stats" in r.getMessage()]
    assert lines, "every tick must be logged even when notices_enqueued==0"
    assert "wedge_notices_enqueued" in lines[-1]
    assert "wedge_parents_scanned" in lines[-1]


def test_PIN_F2E_02(monkeypatch):
    """A deduped wedge tick surfaces wedge_suppressed_dedup_tick == 1."""
    monkeypatch.setattr(
        "daemon.services.waiting_children_watchdog."
        "anchor_has_unsettled_commission",
        lambda engine, instance_id: False,
        raising=False,
    )
    wd = _wedged_watchdog()
    import asyncio
    loop = asyncio.new_event_loop()
    loop.run_until_complete(wd.run_once())  # tick 1: notice
    stats = loop.run_until_complete(wd.run_once())  # tick 2: dedupe
    assert stats.get("wedge_suppressed_dedup_tick") == 1


def test_PIN_F2E_03(monkeypatch):
    """A tick with an absent REQUIRED probe surfaces legs_unknown_tick == 1."""
    monkeypatch.setattr(
        "daemon.services.waiting_children_watchdog."
        "anchor_has_unsettled_commission",
        lambda engine, instance_id: False,
        raising=False,
    )
    wd = _wedged_watchdog(no_task_repo=True)
    import asyncio
    stats = asyncio.new_event_loop().run_until_complete(wd.run_once())
    assert (stats.get("legs_unknown_tick") or 0) == 1, (
        "EXACTLY ONE unknown increment per UNKNOWN leg per tick (N3: "
        f"count at the DISPATCH layer only) — got {stats.get('legs_unknown_tick')!r}"
    )


def test_PIN_F2E_04():
    """Tick stats carry the full wedge/leg key set (base: 4-key dict)."""
    wd = _wd(enabled=False)
    import asyncio
    stats = asyncio.new_event_loop().run_until_complete(wd.run_once())
    for key in ("wedge_notices_enqueued_tick", "wedge_suppressed_dedup_tick",
                "wedge_suppressed_leg_tick", "legs_unknown_tick",
                "legs_no_evidence_tick", "wedge_ratchet_cleared_tick"):
        assert stats.get(key) == 0


async def test_PIN_F2E_05_leg4_holding_counts_suppression(monkeypatch):
    """N6: a HOLDING Leg 4 increments ``wedge_suppressed_leg_tick``.

    At pre-fix head the suppression counter counted ONLY Legs 1-3 — a
    Leg-4 hold (a live resumable descendant) suppressed the notice
    INVISIBLY. Exactly one increment per holding leg, comparable with
    Legs 1-3.
    """

    async def _live_tree(**_kwargs):
        return SimpleNamespace(
            live=True, reason="descendant-live", error=False, timed_out=False,
        )

    monkeypatch.setattr(_wcw, "evaluate_mission_live", _live_tree)
    monkeypatch.setattr(
        _wcw, "anchor_has_unsettled_commission",
        lambda engine, instance_id: False, raising=False,
    )
    repo = MagicMock()
    repo.list_live_delivery_tasks_for_instance = MagicMock(return_value=[])
    wd = _wd(task_repo=repo)
    verdict, leg = await wd._has_legitimate_wake_source("p")
    assert verdict is True, f"Leg 4 must HOLD; got verdict={verdict!r}"
    assert leg == getattr(
        _wcw.WaitingChildrenWatchdog, "_WAKE_LEG_RESUMABLE_DESCENDANT",
        "resumable_descendant",
    ), f"the holding leg must be Leg 4; got {leg!r}"
    assert getattr(wd, "_wedge_suppressed_leg_tick", 0) == 1, (
        "a holding Leg 4 must increment wedge_suppressed_leg_tick "
        f"EXACTLY ONCE (N6) — got {getattr(wd, '_wedge_suppressed_leg_tick', 0)}"
    )


async def test_PIN_F2E_06_leg5_holding_counts_suppression(monkeypatch):
    """N6: a HOLDING Leg 5 increments ``wedge_suppressed_leg_tick``.

    The same defect shape as Leg 4: the counter missed Leg 5's hold
    (an unsettled mission commission suppressing the notice). The
    increment must be comparable with the other legs — exactly one.
    """

    async def _dead_tree(**_kwargs):
        return SimpleNamespace(
            live=False, reason="neutral", error=False, timed_out=False,
        )

    monkeypatch.setattr(_wcw, "evaluate_mission_live", _dead_tree)
    monkeypatch.setattr(
        _wcw, "anchor_has_unsettled_commission",
        lambda engine, instance_id: True, raising=False,
    )
    repo = MagicMock()
    repo.list_live_delivery_tasks_for_instance = MagicMock(return_value=[])
    wd = _wd(task_repo=repo)
    verdict, leg = await wd._has_legitimate_wake_source("p")
    assert verdict is True, f"Leg 5 must HOLD; got verdict={verdict!r}"
    assert leg == getattr(
        _wcw.WaitingChildrenWatchdog, "_WAKE_LEG_MISSION_COMMISSION",
        "unsettled_mission_commission",
    ), f"the holding leg must be Leg 5; got {leg!r}"
    assert getattr(wd, "_wedge_suppressed_leg_tick", 0) == 1, (
        "a holding Leg 5 must increment wedge_suppressed_leg_tick "
        f"EXACTLY ONCE (N6) — got {getattr(wd, '_wedge_suppressed_leg_tick', 0)}"
    )


def _wedged_watchdog(*, no_task_repo=False):
    """A minimal WC parent with zero children and zero carrier."""
    repo = MagicMock()
    repo.list_waiting_children_parents = MagicMock(return_value=["p"])
    repo.list_hung_children_for_parent = MagicMock(return_value=[])
    repo.parents_with_non_terminal_children = MagicMock(return_value=set())
    repo.get = MagicMock(return_value=SimpleNamespace(status="waiting_children"))
    repo.get_tree_ids_permanent = MagicMock(return_value=[])
    manager = MagicMock()
    manager._engine = None
    manager.enqueue_message = AsyncMock()
    task_repo = MagicMock()
    task_repo.list_live_process_report_carriers_for_instance = MagicMock(return_value=[])
    task_repo.list_live_delivery_tasks_for_instance = MagicMock(return_value=[])
    if no_task_repo:
        manager._task_repo = None
        task_repo = None
    else:
        manager._task_repo = task_repo
    wd = _wcw.WaitingChildrenWatchdog(
        instance_repository=repo, manager=manager, enabled=True,
        task_repository=task_repo, interval_seconds=1, hang_threshold_seconds=1,
    )
    return wd
