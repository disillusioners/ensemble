"""H1 — the backstop STARTS on a FIRST boot.

Root cause: ``manager.scheduling_service`` is a LAZY mount — the module's
``configure(...)`` (which sets ``_deps.source_registry``) runs only on
FIRST ACCESS of that property. The watchdog arms BEFORE anything touches
the seam, so the backstop's start failed with "scheduling_service is not
configured: source_registry missing" and the row stayed
``status=starting`` (retry next boot). The fix touches the seam inside
``ensure_backstop_schedule`` (idempotent) — the guard is UNCHANGED; it is
simply satisfied. Red-on-mutant: removing the touch reproduces the
"source_registry missing" guard and the start assert goes RED.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from .conftest import FakeManager
from .test_b2_review_rounds import _Repo


class _LazySchedulingManager(FakeManager):
    """Mimics InstanceManager's LAZY ``scheduling_service`` property:
    the FIRST access runs the module's ``configure(...)``."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_registry = None
        self.configured = 0

    @property
    def scheduling_service(self):
        import daemon.services.scheduling_service as ss

        ss.configure(
            source_repo=self._source_repository,
            source_registry=self.source_registry,
            project_repository=None,
        )
        self.configured += 1
        return ss


class _FakeRegistry:
    def __init__(self):
        self.started: list[str] = []
        self.registered = None

    async def _create_adapter_from_config(self, row):
        return SimpleNamespace(source_id=getattr(row, "source_id", "x"))

    def register(self, adapter):
        self.registered = adapter

    async def start_adapter(self, source_id):
        self.started.append(source_id)
        return True


@pytest.mark.asyncio
async def test_h1_backstop_starts_on_first_boot(engine, monkeypatch):
    import daemon.services.scheduling_service as ss

    # Simulate a FIRST boot: the module deps are unconfigured.
    monkeypatch.setattr(ss, "_deps", ss._Deps())

    fake_registry = _FakeRegistry()
    repo = _Repo(engine)
    manager = _LazySchedulingManager()
    manager._source_repository = repo
    manager.source_registry = fake_registry

    from daemon.services.disk_watchdog.service import DiskWatchdogService

    svc = DiskWatchdogService(
        manager=manager,
        engine=engine,
        config=None,
        ensure_backstop=False,
        skill_head_guard_required=False,
        sampler=SimpleNamespace(tick_count=0),
    )
    sid = await svc.ensure_backstop_schedule()
    assert sid, "the backstop was not ensured"

    # The FIRST boot STARTED it: the lazy seam was configured by the
    # watchdog's own touch, the guard was satisfied (not weakened), and
    # the adapter start ran.
    assert manager.configured >= 1, "the scheduling seam was never touched"
    assert ss._deps.source_registry is fake_registry
    assert fake_registry.started == [sid], (
        "the backstop did not reach the START on first boot "
        f"(started={fake_registry.started})"
    )
    row = repo.get_source_config(sid)
    assert row.system_owned is True
    assert row.config["condition"]["metric"] == (
        "ensemble_disk_watchdog_work_due"
    )
    assert row.config["condition"]["op"] == "gte"
    assert row.config["condition"]["threshold"] == 1
