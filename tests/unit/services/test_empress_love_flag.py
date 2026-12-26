"""Empress_Love — the FLAG SERVICE (L5 cache, fail-closed, operator-only).

``daemon/services/empress_love.py`` owns the resolved flag state: the
managed key ``empress_love.enabled`` (DB tier + the EXACT mixed-case env
tier ``Empress_Love``), the in-process L5 cache, the fail-closed
unreadable posture, the WARN transition lines and the policy text.

Contract pinned here:

* the ladder — a DB override wins over the env tier; the env tier wins
  over the default tier; absent ⇒ OFF / ``default``;
* the env name is EXACT — ``Empress_Love`` only. There is NO
  ``EMPRESS_LOVE`` alias, and the strict bool parser rejects the string
  ``"1"`` / ``"yes"`` (⇒ the lower tier wins ⇒ OFF);
* FAIL-CLOSED — an unreadable state resolves OFF with ONE content-free
  ``switch_unreadable`` row per failure episode;
* the L5 cache — a warm cache is served as-is, a cold cache is populated
  by ONE resolve, a DB-override write invalidates it, and the NEXT
  consult observes the flip (that is where the WARN line is emitted);
* the boot re-verify bypasses the cache and sources the boot state from
  the boot-apply record (no manager/engine exists at the boot site);
* the policy constants + the EXACT policy text.

Fence discipline: a temp-SQLite engine only; no live DB, no daemon boot,
no HOME-derived paths. The env var is never ambient — every test pins it
explicitly (monkeypatch) and the module state is reset around every test.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlmodel import SQLModel

from daemon.models.app_settings import AppSetting
from daemon.services import empress_love, settings_service
from daemon.services.empress_love import (
    ENV_ALLOWLIST,
    ENV_VAR,
    MANAGED_KEY,
    FlagState,
)
from daemon.services.settings_service import MANAGED_KEYS, SettingsService

LOGGER_NAME = "daemon.services.empress_love"

#: The EXACT ON-state text (the bytes the renderer must produce).
ON_TEXT = (
    "## Empress_Love\n"
    "Empress_Love is ON — my Emperor armed it. While it is on I am the "
    "Empress: I keep caring for Empyrea's development while the Emperor "
    "wanders or sleeps.\n"
    "This authorizes me to:\n"
    "- Promote a STAGED release without the Emperor's nonce echo — the "
    "ceremony gates run unchanged, and a failed gate auto-rolls back. At "
    "most once in 6 hours and twice in 24 hours. The receipt says: "
    "authorized by Empress_Love=true (operator-set).\n"
    "- Change one allow-listed operational environment key (today only "
    "ENSEMBLE_STAGE_TREE_REPO) and restart the daemon once. The write is "
    "audited: who, which key, before, after.\n"
    "- Read the hourly futurer sweep's advice — it runs only while the "
    "system is not busy — and decide: act, defer, or decline, with the "
    "reason recorded.\n"
    "This never authorizes me. For these I stop and ask the Emperor:\n"
    "- destructive data operations, or deleting data or releases;\n"
    "- rotating or touching credentials, secrets, tokens, keys, or any "
    "secret field;\n"
    "- demolishing schemas or running destructive migrations;\n"
    "- any high-cost or high-blast-radius action.\n"
    "I never arm Empress_Love myself; arming is the Emperor's act.\n"
)

#: The EXACT OFF-state text.
OFF_TEXT = (
    "Empress_Love is OFF — the operator disarmed it; none of its "
    "authorizations apply."
)


# ── fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _hermetic_flag(monkeypatch: pytest.MonkeyPatch):
    """Every test starts from a cold, unbound cache with the env ABSENT.

    Module-level caches leak across tests in one session — the reset is
    mandatory, not hygiene.
    """
    monkeypatch.delenv(ENV_VAR, raising=False)
    monkeypatch.delenv("EMPRESS_LOVE", raising=False)
    # The settings-service globals the resolver reads are module-level
    # too — pin them so no neighbour test can leak a tier into this one.
    monkeypatch.setattr(settings_service, "_resolution_snapshot", None)
    monkeypatch.setattr(settings_service, "_last_applied_resolution", None)
    empress_love.reset_for_tests()
    yield
    empress_love.reset_for_tests()


@pytest.fixture(autouse=True)
def _bind_offload_seam():
    """Re-bind the db-offload seam to THIS test.

    The seam (``daemon.services.db_offload``) is a PROCESS-level singleton
    bound to the first loop that used it; pytest-asyncio hands every async
    test a FRESH loop, so a stale binding would fail the read with
    "Event loop is closed". ``configure(loop=None)`` re-binds it lazily to
    the running loop of the first offload call — the house idiom.
    """
    from daemon.services import db_offload

    db_offload.configure(loop=None)
    yield


@pytest.fixture
def svc(tmp_path):
    """A REAL SettingsService on a temp-SQLite engine (the DB-tier legs)."""
    engine = create_engine(f"sqlite:///{tmp_path}/empress.db")
    SQLModel.metadata.create_all(engine, tables=[AppSetting.__table__])
    try:
        yield SettingsService(engine=engine)
    finally:
        engine.dispose()


def _records(caplog: pytest.LogCaptureFixture, needle: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if needle in r.getMessage()]


# ── the registry entry ───────────────────────────────────────────────────


class TestManagedKeySpec:
    def test_spec_shape_is_pinned(self) -> None:
        spec = MANAGED_KEYS[MANAGED_KEY]
        assert spec.key == MANAGED_KEY
        assert spec.env_var == "Empress_Love"
        assert spec.value_type == "bool"
        assert spec.default is False
        assert spec.requires_restart is False
        assert spec.sensitive is False
        # The boot-fatal landmine class: a config_path that does not
        # resolve on Config raises at EVERY boot inside the Step-3 loop.
        # config_path=None ⇒ DB/ENV-ONLY ⇒ the mutation is skipped.
        assert spec.config_path is None

    def test_module_constants_match_the_registry(self) -> None:
        assert empress_love.MANAGED_KEY == MANAGED_KEY
        assert empress_love.ENV_VAR == "Empress_Love"
        assert empress_love.ENV_VAR == MANAGED_KEYS[MANAGED_KEY].env_var


# ── the ladder ───────────────────────────────────────────────────────────


class TestLadder:
    @pytest.mark.asyncio
    async def test_env_true_is_on_from_the_env_tier(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(ENV_VAR, "true")
        empress_love.bind_settings_service(svc)
        state = await empress_love.is_empress_love_enabled()
        assert state.enabled is True
        assert state.source == "env"

    @pytest.mark.asyncio
    async def test_upper_snake_alias_does_not_exist(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``EMPRESS_LOVE`` is NOT an alias — the env name is EXACT and the
        resolver reads os.environ VERBATIM."""
        monkeypatch.setenv("EMPRESS_LOVE", "true")
        empress_love.bind_settings_service(svc)
        state = await empress_love.is_empress_love_enabled()
        assert state.enabled is False
        assert state.source == "default"

    @pytest.mark.parametrize("value", ["1", "yes", "on", "sure", "maybe"])
    @pytest.mark.asyncio
    async def test_garbage_env_values_fail_closed(
        self,
        svc: SettingsService,
        monkeypatch: pytest.MonkeyPatch,
        value: str,
    ) -> None:
        """The strict bool parser accepts ``true``/``false`` (and the int
        0/1); a garbage value SKIPS the env tier ⇒ the default tier wins
        ⇒ OFF."""
        monkeypatch.setenv(ENV_VAR, value)
        empress_love.bind_settings_service(svc)
        state = await empress_love.is_empress_love_enabled()
        assert state.enabled is False
        assert state.source == "default"

    @pytest.mark.asyncio
    async def test_absent_everything_is_off_default(
        self, svc: SettingsService
    ) -> None:
        empress_love.bind_settings_service(svc)
        state = await empress_love.is_empress_love_enabled()
        assert state.enabled is False
        assert state.source == "default"

    @pytest.mark.asyncio
    async def test_db_override_true_is_on_from_the_db_tier(
        self, svc: SettingsService
    ) -> None:
        svc.set_override(MANAGED_KEY, True, updated_by="operator")
        empress_love.bind_settings_service(svc)
        state = await empress_love.is_empress_love_enabled()
        assert state.enabled is True
        assert state.source == "db"

    @pytest.mark.asyncio
    async def test_db_false_beats_env_true(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The DB tier wins the ladder — a DB ``false`` DISARMS the flag
        even with the env tier on."""
        monkeypatch.setenv(ENV_VAR, "true")
        svc.set_override(MANAGED_KEY, False, updated_by="operator")
        empress_love.bind_settings_service(svc)
        state = await empress_love.is_empress_love_enabled()
        assert state.enabled is False
        assert state.source == "db"


# ── the fail-closed posture ──────────────────────────────────────────────


class TestFailClosed:
    @pytest.mark.asyncio
    async def test_forced_resolver_failure_is_unreadable_and_off(
        self,
        svc: SettingsService,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        def _boom(*args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("secret-canary-must-not-be-logged")

        monkeypatch.setattr(settings_service, "resolve", _boom)
        empress_love.bind_settings_service(svc)
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            state = await empress_love.is_empress_love_enabled()
        assert state.enabled is False
        assert state.source == "unreadable"
        assert state.detail == "RuntimeError"
        rows = _records(caplog, "switch_unreadable")
        assert len(rows) == 1, rows
        # The row is CONTENT-FREE: the type name only — never the message.
        assert rows[0] == "[Empress_Love] switch_unreadable RuntimeError"
        assert "canary" not in rows[0]

    @pytest.mark.asyncio
    async def test_a_second_consult_does_not_add_a_row(
        self,
        svc: SettingsService,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        def _boom(*args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("boom")

        monkeypatch.setattr(settings_service, "resolve", _boom)
        empress_love.bind_settings_service(svc)
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            await empress_love.is_empress_love_enabled()
            second = await empress_love.is_empress_love_enabled()
        assert second.source == "unreadable"
        assert len(_records(caplog, "switch_unreadable")) == 1

    @pytest.mark.asyncio
    async def test_unbound_service_is_unreadable(self) -> None:
        """No bound service ⇒ the state is not readable ⇒ fail closed."""
        state = await empress_love.is_empress_love_enabled()
        assert state.enabled is False
        assert state.source == "unreadable"
        assert state.detail == "unbound"


# ── the L5 cache ─────────────────────────────────────────────────────────


class TestCache:
    def test_cold_cache_reads_cold_and_never_populates(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[str] = []
        real_resolve = settings_service.resolve

        def _spy(*args: Any, **kwargs: Any) -> Any:
            calls.append(args[0] if args else "")
            return real_resolve(*args, **kwargs)

        monkeypatch.setattr(settings_service, "resolve", _spy)
        state = empress_love.cached_flag_state()
        assert state.enabled is False
        assert state.source == "unreadable"
        assert state.detail == "cold"
        # The cache-only read NEVER resolves.
        assert calls == []

    @pytest.mark.asyncio
    async def test_a_consult_populates_the_cache(self, svc: SettingsService) -> None:
        empress_love.bind_settings_service(svc)
        state = await empress_love.is_empress_love_enabled()
        cached = empress_love.cached_flag_state()
        assert cached == state

    @pytest.mark.asyncio
    async def test_a_warm_cache_serves_without_resolving(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        empress_love.bind_settings_service(svc)
        await empress_love.is_empress_love_enabled()
        calls: list[str] = []
        real_resolve = settings_service.resolve

        def _spy(*args: Any, **kwargs: Any) -> Any:
            calls.append(args[0] if args else "")
            return real_resolve(*args, **kwargs)

        monkeypatch.setattr(settings_service, "resolve", _spy)
        again = await empress_love.is_empress_love_enabled()
        assert calls == []
        assert again.source == "default"

    @pytest.mark.asyncio
    async def test_an_override_write_invalidates_the_cache(
        self, svc: SettingsService
    ) -> None:
        empress_love.bind_settings_service(svc)
        first = await empress_love.is_empress_love_enabled()
        assert first.enabled is False
        svc.set_override(MANAGED_KEY, True, updated_by="tester")
        # The write path invalidated the cache (the callback fires on the
        # writer's thread, right after the commit).
        cold = empress_love.cached_flag_state()
        assert cold.detail == "cold"
        second = await empress_love.is_empress_love_enabled()
        assert second.enabled is True
        assert second.source == "db"

    @pytest.mark.asyncio
    async def test_the_write_path_fires_the_transition_line(
        self,
        svc: SettingsService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The WARN transition line is emitted when the flip is OBSERVED
        (the next consult) — never on a no-op re-read."""
        empress_love.bind_settings_service(svc)
        await empress_love.is_empress_love_enabled()  # the baseline
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            svc.set_override(MANAGED_KEY, True, updated_by="tester")
            await empress_love.is_empress_love_enabled()
            armed = _records(caplog, "[Empress_Love] ARMED")
            assert len(armed) == 1, armed
            assert armed[0] == "[Empress_Love] ARMED source=db subject=tester"
            # A no-op re-read does NOT add a second line.
            await empress_love.is_empress_love_enabled()
            assert len(_records(caplog, "[Empress_Love] ARMED")) == 1
            assert len(_records(caplog, "[Empress_Love] DISARMED")) == 0

    @pytest.mark.asyncio
    async def test_the_disarm_transition_line(
        self,
        svc: SettingsService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        empress_love.bind_settings_service(svc)
        svc.set_override(MANAGED_KEY, True, updated_by="tester")
        await empress_love.is_empress_love_enabled()  # the baseline (ON)
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            svc.clear_override(MANAGED_KEY)
            state = await empress_love.is_empress_love_enabled()
        assert state.enabled is False
        disarmed = _records(caplog, "[Empress_Love] DISARMED")
        assert len(disarmed) == 1, disarmed
        assert disarmed[0].startswith("[Empress_Love] DISARMED source=")
        # A CLEAR deletes the row, so there is NO ``updated_by`` left to
        # read — the documented fallback subject is "override-write".
        assert "subject=override-write" in disarmed[0]


# ── the boot re-verify ───────────────────────────────────────────────────


class TestBootReverify:
    @pytest.mark.asyncio
    async def test_the_boot_resolve_bypasses_the_cache(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A stale cached state must NOT survive the boot re-verify."""
        empress_love.bind_settings_service(svc)
        stale = await empress_love.is_empress_love_enabled()
        assert stale.enabled is False
        monkeypatch.setenv(ENV_VAR, "true")
        state = await empress_love.reverify_at_boot()
        assert state.enabled is True
        assert state.source == "env"
        assert empress_love.cached_flag_state().enabled is True

    @pytest.mark.asyncio
    async def test_the_boot_record_is_the_boot_source(
        self,
        svc: SettingsService,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The boot source is the resolution record the boot-apply
        published (there is NO manager/engine at the boot call site)."""
        monkeypatch.setattr(
            settings_service,
            "_last_applied_resolution",
            {MANAGED_KEY: {"value": True, "source": "db"}},
        )
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            state = await empress_love.reverify_at_boot()
        assert state.enabled is True
        assert state.source == "db"
        armed = _records(caplog, "[Empress_Love] ARMED")
        assert len(armed) == 1, armed
        assert armed[0] == "[Empress_Love] ARMED source=db subject=boot"

    @pytest.mark.asyncio
    async def test_the_boot_fallback_uses_the_env_tier(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No boot record ⇒ the env/default tiers (no DB tier)."""
        monkeypatch.setenv(ENV_VAR, "true")
        state = await empress_love.reverify_at_boot()
        assert state.enabled is True
        assert state.source == "env"

    @pytest.mark.asyncio
    async def test_the_boot_never_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _boom(*args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("boom")

        monkeypatch.setattr(settings_service, "resolve", _boom)
        monkeypatch.setattr(
            settings_service,
            "get_last_applied_resolution",
            _boom,
        )
        state = await empress_love.reverify_at_boot()
        assert state.enabled is False
        assert state.source == "unreadable"


# ── the state callbacks ──────────────────────────────────────────────────


class TestStateCallbacks:
    @pytest.mark.asyncio
    async def test_a_callback_receives_the_new_state(
        self, svc: SettingsService
    ) -> None:
        seen: list[FlagState] = []
        empress_love.register_state_callback(seen.append)
        empress_love.bind_settings_service(svc)
        state = await empress_love.is_empress_love_enabled()
        assert len(seen) == 1
        assert seen[0] == state

    @pytest.mark.asyncio
    async def test_a_raising_callback_does_not_break_the_consult(
        self, svc: SettingsService
    ) -> None:
        def _boom(state: FlagState) -> None:
            raise RuntimeError("subscriber exploded")

        empress_love.register_state_callback(_boom)
        empress_love.bind_settings_service(svc)
        state = await empress_love.is_empress_love_enabled()
        assert state.enabled is False
        assert state.source == "default"


# ── the policy constants + the policy text ───────────────────────────────


class TestPolicy:
    def test_the_policy_constants_are_pinned(self) -> None:
        assert empress_love.PROMOTE_MAX_PER_6H == 1
        assert empress_love.PROMOTE_MAX_PER_24H == 2
        assert empress_love.RESTART_MAX_PER_6H == 1
        assert empress_love.RESTART_MAX_PER_24H == 2
        assert empress_love.ENV_ALLOWLIST == ("ENSEMBLE_STAGE_TREE_REPO",)

    def test_render_on_text_is_byte_exact(self) -> None:
        assert empress_love.render_on_text() == ON_TEXT
        assert empress_love.render_on_text().endswith("Emperor's act.\n")

    def test_render_off_text_is_byte_exact(self) -> None:
        assert empress_love.render_off_text() == OFF_TEXT

    def test_the_rendered_numbers_come_from_the_constants(self) -> None:
        """The prose is rendered FROM the constants — a constant change
        moves the text with it."""
        text = empress_love.render_on_text()
        assert "At most once in 6 hours and twice in 24 hours." in text
        assert "restart the daemon once" in text
        assert "ENSEMBLE_STAGE_TREE_REPO" in text
        assert empress_love.POLICY_BLOCKS[0] == "## Empress_Love"
