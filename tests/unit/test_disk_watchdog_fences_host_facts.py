"""Pins for disk-watchdog fences + host facts.

Covers the module-scoped ``_fences_module`` fixture (syspath prepend + undo),
the ``_fences_under_env`` reload/restore contract, and the fail-closed
dispatch guard incl. the sys.modules poison test.
"""

import contextlib
import importlib
import socket
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The fences module under test. It is imported by the module-scoped
#: ``_fences_module`` fixture - which puts the repo root on ``sys.path`` for
#: the duration and REMOVES it again - never by an unrestored module-level
#: ``sys.path.insert`` (which survived for every later test in the session).
F = None


@pytest.fixture(scope="module", autouse=True)
def _fences_module():
    """The fences module, imported with the repo root on ``sys.path`` - RESTORED.

    The old form inserted the repo root into ``sys.path`` at MODULE level and
    NEVER removed it, so the entry survived for every later test in the
    session. ``pytest.MonkeyPatch.syspath_prepend`` removes it again at
    teardown, so the session's ``sys.path`` is unchanged. The module is
    exposed as the module-level ``F`` (the tests use it for the reloads).
    """
    global F
    mp = pytest.MonkeyPatch()
    mp.syspath_prepend(str(REPO_ROOT))
    try:
        from daemon.services.disk_watchdog import fences as fences_mod
        F = fences_mod
        yield fences_mod
    finally:
        mp.undo()


@contextlib.contextmanager
def _fences_under_env(monkeypatch):
    """The fences module, RELOADED under the CURRENT env - and RESTORED after.

    The module resolves its host facts at IMPORT time, so a test that
    points it at a synthetic facts file must reload it. Without the
    restore the session's module state LEAKS: a stale ``_HOST_KEY`` /
    ``NEVER_RECLAIMABLE`` survives for every later test in the session.
    The restore lives in a ``finally`` - it runs even when the test
    FAILS. Same pattern as
    ``tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py``.
    """
    try:
        importlib.reload(F)
        yield F
    finally:
        monkeypatch.undo()
        importlib.reload(F)


def test_resolved_host_never_reclaimable_from_facts(monkeypatch):
    # point at the real facts file
    facts = REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts"
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", socket.gethostname().split(".")[0])
    with _fences_under_env(monkeypatch):
        assert F.HOST_FACTS_STATUS == "ok"
        assert len(F.NEVER_RECLAIMABLE) > 0
        assert F.HOST_FACTS_UNRESOLVED is False


def test_unresolved_host_fence_text_unresolved(monkeypatch):
    facts = REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts"
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "no-such-host-xyz-999")
    with _fences_under_env(monkeypatch):
        assert F.HOST_FACTS_UNRESOLVED is True
        assert "UNRESOLVED" in F.FENCE_TEXT
        assert "forbidden" in F.FENCE_TEXT.lower() or "forbid" in F.FENCE_TEXT.lower()


def test_empty_protected_list_fence_text_unresolved(monkeypatch, tmp_path):
    facts = tmp_path / "empty.facts"
    facts.write_text("host emptyhost\n")
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "emptyhost")
    with _fences_under_env(monkeypatch):
        assert F.HOST_FACTS_UNRESOLVED is True
        assert "UNRESOLVED" in F.FENCE_TEXT


def test_malformed_facts_fence_text_unresolved(monkeypatch, tmp_path):
    facts = tmp_path / "bad.facts"
    facts.write_text("garbage line\n")
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "nea")
    with _fences_under_env(monkeypatch):
        assert F.HOST_FACTS_UNRESOLVED is True
        assert "UNRESOLVED" in F.FENCE_TEXT


def test_actuation_skips_dispatch_when_unresolved(monkeypatch, tmp_path):
    import asyncio
    from daemon.services.disk_watchdog.actuation import Actuator
    from daemon.services.disk_watchdog.evaluator import Evaluator
    from daemon.services.disk_watchdog.fences import Fences
    from sqlmodel import SQLModel, create_engine
    from sqlalchemy.pool import StaticPool

    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert, DiskWatchdogLaneAnchor, DiskWatchdogSample, DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.message_queue.models import MessageQueue  # noqa: F401
    from daemon.repositories.source.models import SourceConfig  # noqa: F401
    from tests.unit.services.disk_watchdog.conftest import make_sample, watchdog_config

    d = tmp_path / "scratch"
    d.mkdir()
    facts = d / "empty.facts"
    facts.write_text("host emptyhost\n")
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "emptyhost")

    import daemon.services.disk_watchdog.fences as fmod

    with _fences_under_env(monkeypatch):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        SQLModel.metadata.create_all(engine)
        cfg = watchdog_config()
        ev = Evaluator(cfg)
        fences = Fences(engine, cfg)
        act = Actuator(engine, cfg, evaluator=ev, fences=fences, job_queue_service_provider=lambda: None, agent_exists=lambda _a: True)

        # make resolve_host_facts report unresolved
        monkeypatch.setattr(fmod, "resolve_host_facts", lambda *a, **k: (True, "unresolved"), raising=False)

        verdict = ev.evaluate([make_sample(used_ratio=0.99, offset_s=0.0), make_sample(used_ratio=0.99, offset_s=300.0)])
        async def run():
            return await act.dispatch_reclaim_lane(verdict, mode="manual")
        res = asyncio.run(run())
        assert res.dispatched is False
        assert "host facts unresolved" in (res.refused_reason or "")


def test_actuation_guard_fail_closed_on_import_error(monkeypatch):
    import asyncio
    import sys
    from daemon.services.disk_watchdog.actuation import Actuator
    from daemon.services.disk_watchdog.evaluator import Evaluator
    from daemon.services.disk_watchdog.fences import Fences
    from sqlmodel import SQLModel, create_engine
    from sqlalchemy.pool import StaticPool

    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert, DiskWatchdogLaneAnchor, DiskWatchdogSample, DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.message_queue.models import MessageQueue  # noqa: F401
    from daemon.repositories.source.models import SourceConfig  # noqa: F401
    from tests.unit.services.disk_watchdog.conftest import make_sample

    with _fences_under_env(monkeypatch):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        SQLModel.metadata.create_all(engine)
        from tests.unit.services.disk_watchdog.conftest import watchdog_config
        cfg = watchdog_config()
        ev = Evaluator(cfg)
        fences = Fences(engine, cfg)
        act = Actuator(engine, cfg, evaluator=ev, fences=fences, job_queue_service_provider=lambda: None, agent_exists=lambda _a: True)
        # Make the fences module import fail inside the guard (hermetic restore)
        monkeypatch.setitem(sys.modules, "daemon.services.disk_watchdog.fences", None)
        verdict = ev.evaluate([make_sample(used_ratio=0.99, offset_s=0.0), make_sample(used_ratio=0.99, offset_s=300.0)])
        async def run():
            return await act.dispatch_reclaim_lane(verdict, mode="manual")
        res = asyncio.run(run())
        assert res.dispatched is False
        assert "host-facts guard unavailable" in (res.refused_reason or "")
