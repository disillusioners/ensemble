"""F-CACHE-3 + F5 — the bound's cache fail-safe and the boot wiring.

F-CACHE-3 (commit 7, 2026-12-08): ``background_admission.configure()``
claims, on a failed callback registration, that "the bound is re-resolved
per read (no cache invalidation)" — but the code kept serving ``_cache``,
i.e. a STALE bound until a daemon restart. The fix DISABLES the cache when
the invalidation seam cannot be registered, so a DB override is observed
on the NEXT read, and the warning names the degraded mode.

F5: ``InstanceManager.set_settings_service(service)`` must wire
``background_admission.configure(...)`` (with the pool from
``config.limits``), idempotently and defensively.

Runs on SQLite in-memory — no PostgreSQL, no live DB, no network.
"""

from __future__ import annotations

import logging

import pytest
from sqlalchemy import create_engine
from sqlmodel import SQLModel

from daemon.services import background_admission
from daemon.services.settings_service import SettingsService

BACKGROUND_BOUND_KEY = background_admission.BACKGROUND_BOUND_KEY


@pytest.fixture(autouse=True)
def _reset_module():
    background_admission.reset_for_tests()
    yield
    background_admission.reset_for_tests()


@pytest.fixture
def engine():
    e = create_engine("sqlite://")
    SQLModel.metadata.create_all(e)
    return e


class _NoRegisterSettingsService(SettingsService):
    """A real SettingsService whose callback registration RAISES."""

    def register_override_changed_callback(self, callback):
        raise RuntimeError("registration refused")


class _NoSeamSettingsService(SettingsService):
    """A real SettingsService with NO registration seam at all."""


# ── F-CACHE-3 ────────────────────────────────────────────────────────────────


class TestCacheFailSafe:
    def test_a_raising_registration_disables_the_cache_and_names_it(
        self, engine, caplog
    ):
        """F-CACHE-3: registration raises ⇒ UNCACHED reads, warned."""
        service = _NoRegisterSettingsService(engine=engine)
        with caplog.at_level(logging.WARNING):
            background_admission.configure(settings_service=service)
        warnings = [
            r.getMessage()
            for r in caplog.records
            if r.levelno >= logging.WARNING
        ]
        assert any(
            "CACHE IS DISABLED" in m for m in warnings
        ), f"the degraded mode must be NAMED in a warning; got {warnings!r}"

        # The first read caches 0 (the default).
        assert background_admission.resolve_background_bound().value == 0

        # A DB override arrives WITHOUT any invalidation callback...
        service.set_override(BACKGROUND_BOUND_KEY, 8)
        # ...and the NEXT read MUST observe it (uncached — no stale bound).
        bound = background_admission.resolve_background_bound()
        assert bound.value == 8, (
            "F-CACHE-3: a failed registration must NOT pin a stale bound — "
            "the next read must see the DB override without a restart"
        )
        assert bound.source == "db"

    def test_a_missing_registration_seam_also_disables_the_cache(
        self, engine, caplog
    ):
        """A service with NO registration seam cannot invalidate ⇒ uncached."""
        service = _NoSeamSettingsService(engine=engine)
        # Remove the seam entirely (the duck-typed test-double shape).
        service.register_override_changed_callback = None  # type: ignore[assignment]
        with caplog.at_level(logging.WARNING):
            background_admission.configure(settings_service=service)
        assert any(
            "CACHE IS DISABLED" in r.getMessage() for r in caplog.records
        )
        assert background_admission.resolve_background_bound().value == 0

        # Bypass the (absent) seam: write the row directly through a
        # separate real service on the SAME engine.
        SettingsService(engine=engine).set_override(BACKGROUND_BOUND_KEY, 5)
        assert background_admission.resolve_background_bound().value == 5

    def test_a_working_registration_keeps_the_cache_and_invalidates_on_write(
        self, engine
    ):
        """The healthy path: cached, and a write invalidates it."""
        service = SettingsService(engine=engine)
        background_admission.configure(settings_service=service)
        assert background_admission.resolve_background_bound().value == 0
        service.set_override(BACKGROUND_BOUND_KEY, 3)
        # The callback invalidated the cache ⇒ the next read sees 3.
        assert background_admission.resolve_background_bound().value == 3


# ── F5 — the boot wiring ─────────────────────────────────────────────────────


class _Limits:
    worker_pool_size = 10
    chat_worker_pool_size = 2


class _Config:
    limits = _Limits()


class _ManagerStub:
    """The minimum a real ``set_settings_service`` binding needs."""

    def __init__(self) -> None:
        self.config = _Config()
        self._decision_kill_resolver = None


class TestBootWiring:
    def test_set_settings_service_wires_configure_with_the_config_pool(
        self, engine
    ):
        """F5: the manager's setter wires ``background_admission.configure``."""
        from daemon.manager import InstanceManager

        service = SettingsService(engine=engine)
        manager = _ManagerStub()
        # Bind the REAL method onto the stub (the house pattern).
        _ManagerStub.set_settings_service = InstanceManager.set_settings_service  # type: ignore[attr-defined]

        manager.set_settings_service(service)  # type: ignore[attr-defined]

        # The module is now wired to the service AND to the pool provider.
        service.set_override(BACKGROUND_BOUND_KEY, 4)
        bound = background_admission.resolve_background_bound()
        assert bound.value == 4
        assert bound.source == "db"
        # The pool comes from config.limits (10 + 2), NOT the module default.
        assert bound.pool == 12

    def test_the_wiring_is_idempotent(self, engine):
        """A second configure with the same service must not double-register."""
        from daemon.manager import InstanceManager

        service = SettingsService(engine=engine)
        manager = _ManagerStub()
        _ManagerStub.set_settings_service = InstanceManager.set_settings_service  # type: ignore[attr-defined]

        manager.set_settings_service(service)  # type: ignore[attr-defined]
        before = len(service._override_changed_callbacks)
        manager.set_settings_service(service)  # type: ignore[attr-defined]
        after = len(service._override_changed_callbacks)
        assert after == before, (
            "re-configuring on the SAME service must not append a second "
            "identical callback"
        )

    def test_the_wiring_is_defensive(self, engine):
        """A manager whose config lacks ``limits`` must not break the boot."""
        from daemon.manager import InstanceManager

        service = SettingsService(engine=engine)

        class _BrokenLimits:
            @property
            def worker_pool_size(self):
                raise RuntimeError("no limits")

        class _BrokenConfig:
            limits = _BrokenLimits()

        class _Stub:
            def __init__(self):
                self.config = _BrokenConfig()
                self._decision_kill_resolver = None

        _Stub.set_settings_service = InstanceManager.set_settings_service  # type: ignore[attr-defined]
        stub = _Stub()
        # Must not raise — the boot wiring is wrapped.
        stub.set_settings_service(service)
        # The pool degrades to the default (the provider failure is caught).
        assert background_admission.resolve_background_bound().pool == 7
