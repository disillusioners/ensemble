"""Watchdog truth-convergence pins (P2-9a): F2-A, F2-F, F2-I.

Every pin is BEHAVIOURAL at base: it drives a seam that exists at both
base and head and asserts on a verdict/counter value. Collection-time
import provenance per plan-overview §10.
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


def _make_watchdog(task_repo=None, manager=None):
    if manager is None:
        manager = MagicMock()
        manager._engine = None
        manager._task_repo = task_repo
    return _wcw.WaitingChildrenWatchdog(
        instance_repository=MagicMock(),
        manager=manager,
        enabled=True,
        task_repository=task_repo,
    )


def _wb_probe(wd):
    """Resolve the W-B probe at BOTH trees (renamed in P2-3)."""
    return (
        getattr(wd, "_has_live_witness", None)
        or getattr(wd, "_has_recent_heartbeat", None)
    )


def _wb_repo(*, live_hb, old_hb):
    """Double binding BOTH seam names (head live-only / base unfiltered)."""
    repo = MagicMock()
    repo.child_has_recent_live_heartbeat = MagicMock(return_value=live_hb)
    repo.child_has_recent_heartbeat = MagicMock(return_value=old_hb)
    return repo


def _wb_manager(repo, *, graph=False, graph_raise=False):
    mgr = MagicMock()
    mgr._engine = None
    mgr._task_repo = repo
    if graph_raise:
        mgr.has_live_graph_task = MagicMock(side_effect=RuntimeError("graph boom"))
    else:
        mgr.has_live_graph_task = MagicMock(return_value=graph)
    return mgr


# ── F2-A: Leg 1 REQUIRED + carrier probe ────────────────────────────────

def test_PIN_F2A_01():
    """Absent repo ⇒ UNKNOWN (None) — base duck-type returns False."""
    wd = _make_watchdog(task_repo=None)
    wd._manager._task_repo = None
    assert wd._leg_live_delivery_task("p") is None


def test_PIN_F2A_02():
    """A live process_message delivery task is VISIBLE to the carrier probe.

    Base carrier reads only list_live_process_report_carriers_for_instance
    (empty) ⇒ False; head reads any live delivery task ⇒ True.
    """
    repo = MagicMock()
    repo.list_live_process_report_carriers_for_instance = MagicMock(return_value=[])
    repo.list_live_delivery_tasks_for_instance = MagicMock(return_value=["t"])
    wd = _make_watchdog(task_repo=repo)
    assert wd._has_live_carrier_task("p") is True


async def test_PIN_F2A_03(monkeypatch):
    """UNKNOWN is visible: counted EXACTLY ONCE through the gate.

    N3 re-point (P2 fix pass): the ``legs_unknown_tick`` count lives at
    the DISPATCH layer only (``_has_legitimate_wake_source``) — never
    inside the leg helper. A Leg-1-unwired tick with every other leg
    wired-neutral must surface ``legs_unknown_tick == 1`` (Leg 5's
    dispatch site is the reference layer — comparability across legs).
    """
    monkeypatch.setattr(
        _wcw, "anchor_has_unsettled_commission",
        lambda engine, instance_id: False, raising=False,
    )

    async def _neutral_tree(**_kwargs):
        return SimpleNamespace(
            live=False, reason="neutral", error=False, timed_out=False,
        )

    monkeypatch.setattr(_wcw, "evaluate_mission_live", _neutral_tree)
    wd = _make_watchdog(task_repo=None)
    wd._manager._task_repo = None
    verdict, leg = await wd._has_legitimate_wake_source("p")
    assert verdict is None and leg is None, (
        f"an unwired REQUIRED leg is UNKNOWN; got ({verdict!r}, {leg!r})"
    )
    assert getattr(wd, "_legs_unknown_tick", 0) == 1, (
        "EXACTLY ONE increment per UNKNOWN leg per tick (N3) — got "
        f"{getattr(wd, '_legs_unknown_tick', 0)}"
    )


def test_PIN_F2A_04():
    """OPTIONAL leg unwired ⇒ False + counter (base: no counter)."""
    wd = _make_watchdog(task_repo=None)
    wd._manager._watcher_repo = None
    verdict = wd._leg_armed_job_watch("p")
    assert verdict is False
    assert getattr(wd, "_legs_no_evidence_tick", 0) == 1


# ── F2-F: carrier fallbacks UNKNOWN ─────────────────────────────────────

def test_PIN_F2F_01():
    """No repo / missing method / raising probe ⇒ None (base no-repo ⇒ True)."""
    wd = _make_watchdog(task_repo=None)
    wd._manager._task_repo = None
    assert wd._has_live_carrier_task("p") is None

    wd2 = _make_watchdog(task_repo=MagicMock(spec=[]))
    assert wd2._has_live_carrier_task("p") is None

    repo3 = MagicMock()
    repo3.list_live_delivery_tasks_for_instance.side_effect = RuntimeError("boom")
    wd3 = _make_watchdog(task_repo=repo3)
    assert wd3._has_live_carrier_task("p") is None


# ── F2-I: W-B witness (polymorphic probe, both seam names bound) ────────

def test_PIN_F2I_01():
    """Finished-by-fact child does not suppress: unfiltered heartbeat True,
    live-only heartbeat False, no graph task ⇒ verdict False (base True).
    """
    repo = _wb_repo(live_hb=False, old_hb=True)
    wd = _make_watchdog(task_repo=repo, manager=_wb_manager(repo, graph=False))
    assert _wb_probe(wd)("c", 60) is False


def test_PIN_F2I_02():
    """CONTROL — a live heartbeating child suppresses at BOTH trees."""
    repo = _wb_repo(live_hb=True, old_hb=True)
    wd = _make_watchdog(task_repo=repo, manager=_wb_manager(repo, graph=False))
    assert _wb_probe(wd)("c", 60) is True


def test_PIN_F2I_03(monkeypatch):
    """Witness fault ⇒ None (base assume-alive True); counted ONCE per
    tick at the W-B call site.

    N3 re-point (P2 fix pass): the count is owned by the W-B CALL SITE
    (``run_once``'s hang pass) — never inside the witness helper. The
    helper's own increment was the DOUBLE-COUNT defect; the full tick
    must surface EXACTLY ONE increment.
    """
    repo = _wb_repo(live_hb=False, old_hb=False)
    repo.child_has_recent_live_heartbeat = MagicMock(side_effect=RuntimeError("hb boom"))
    repo.child_has_recent_heartbeat = MagicMock(side_effect=RuntimeError("hb boom"))
    wd = _make_watchdog(task_repo=repo, manager=_wb_manager(repo, graph=False))
    assert _wb_probe(wd)("c", 60) is None
    # ── N3: the tick-level count ────────────────────────────────────
    monkeypatch.setattr(
        _wcw, "anchor_has_unsettled_commission",
        lambda engine, instance_id: False, raising=False,
    )
    tick_repo = MagicMock()
    tick_repo.list_waiting_children_parents = MagicMock(return_value=["parent-A"])
    tick_repo.list_hung_children_for_parent = MagicMock(
        return_value=[("child-X", 4000.0)]
    )
    tick_repo.parents_with_non_terminal_children = MagicMock(return_value=set())
    tick_repo.get = MagicMock(
        return_value=SimpleNamespace(status="waiting_children")
    )
    tick_repo.get_tree_ids_permanent = MagicMock(return_value=[])
    manager = MagicMock()
    manager._engine = None
    manager.enqueue_message = AsyncMock()
    tick_task_repo = MagicMock()
    tick_task_repo.child_has_recent_live_heartbeat = MagicMock(
        side_effect=RuntimeError("hb boom")
    )
    tick_task_repo.list_live_delivery_tasks_for_instance = MagicMock(return_value=[])
    tick_wd = _wcw.WaitingChildrenWatchdog(
        instance_repository=tick_repo, manager=manager, enabled=True,
        task_repository=tick_task_repo, interval_seconds=1,
        hang_threshold_seconds=1,
    )
    import asyncio

    stats = asyncio.new_event_loop().run_until_complete(tick_wd.run_once())
    assert (stats.get("legs_unknown_tick") or 0) == 1, (
        "EXACTLY ONE unknown increment per W-B witness fault per tick "
        f"(N3) — got {stats.get('legs_unknown_tick')!r}"
    )


def test_PIN_F2I_04():
    """Live graph task with no live heartbeat ⇒ suppressed (base: probe
    never consults graph task ⇒ False)."""
    repo = _wb_repo(live_hb=False, old_hb=False)
    mgr = _wb_manager(repo, graph=True)
    wd = _make_watchdog(task_repo=repo, manager=mgr)
    assert _wb_probe(wd)("c", 60) is True
    assert mgr.has_live_graph_task.call_count >= 1


def test_PIN_F2I_05():
    """Graph task False with no live heartbeat ⇒ not suppressed, and the
    graph-task probe IS consulted (base: never consulted ⇒ call_count 0)."""
    repo = _wb_repo(live_hb=False, old_hb=False)
    mgr = _wb_manager(repo, graph=False)
    wd = _make_watchdog(task_repo=repo, manager=mgr)
    assert _wb_probe(wd)("c", 60) is False
    assert mgr.has_live_graph_task.call_count >= 1


def test_PIN_F2I_06():
    """Raising graph-task probe ⇒ None (base: not consulted ⇒ False)."""
    repo = _wb_repo(live_hb=False, old_hb=False)
    mgr = _wb_manager(repo, graph_raise=True)
    wd = _make_watchdog(task_repo=repo, manager=mgr)
    assert _wb_probe(wd)("c", 60) is None
