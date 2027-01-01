"""Empress_Lovely_Care — the FLAG SERVICE (L5 cache, fail-closed, operator-only).

``daemon/services/empress_lovely_care.py`` owns the resolved flag state: the
managed key ``empress_lovely_care.enabled`` (DB tier + the EXACT mixed-case env
tier ``Empress_Lovely_Care``), the in-process L5 cache, the fail-closed
unreadable posture, the WARN transition lines and the policy text.

Contract pinned here:

* the ladder — a DB override wins over the env tier; the env tier wins
  over the default tier; absent ⇒ OFF / ``default``;
* the env name is EXACT — ``Empress_Lovely_Care`` only. There is NO
  ``EMPRESS_LOVELY_CARE`` alias, NO legacy alias for the name the flag
  carried before the rename (the PRE-RENAME variable arms NOTHING — no
  twin, no fallback), and the strict bool parser rejects the string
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
from daemon.services import empress_lovely_care, settings_service
from daemon.services.empress_lovely_care import (
    ENV_ALLOWLIST,
    ENV_VAR,
    MANAGED_KEY,
    FlagState,
)
from daemon.services.settings_service import MANAGED_KEYS, SettingsService

LOGGER_NAME = "daemon.services.empress_lovely_care"

#: The EXACT ON-state text (the bytes the renderer must produce).
ON_TEXT = (
    "## Empress_Lovely_Care\n"
    "Empress_Lovely_Care is ON — my Emperor armed it. While it is on I am the "
    "Empress: I keep caring for Empyrea's development while the Emperor "
    "wanders or sleeps.\n"
    "This authorizes me to:\n"
    "- Promote a STAGED release without the Emperor's nonce echo — the "
    "ceremony gates run unchanged, and a failed gate auto-rolls back. At "
    "most once in 6 hours and twice in 24 hours. The receipt says: "
    "authorized by Empress_Lovely_Care=true (operator-set).\n"
    "- Change one allow-listed operational environment key (today only "
    "ENSEMBLE_STAGE_TREE_REPO) and restart the daemon once. The write is "
    "audited: who, which key, before, after.\n"
    "- Read the every-two-hours futurer sweep's advice — it runs only while the "
    "system is not busy — and decide: act, defer, or decline, with the "
    "reason recorded.\n"
    "This never authorizes me. For these I stop and ask the Emperor:\n"
    "- destructive data operations, or deleting data or releases;\n"
    "- rotating or touching credentials, secrets, tokens, keys, or any "
    "secret field;\n"
    "- demolishing schemas or running destructive migrations;\n"
    "- any high-cost or high-blast-radius action.\n"
    "I never arm Empress_Lovely_Care myself; arming is the Emperor's act.\n"
)

#: The EXACT OFF-state text.
OFF_TEXT = (
    "Empress_Lovely_Care is OFF — the operator disarmed it; none of its "
    "authorizations apply."
)

#: The EXACT UNREADABLE-state text (DISTINCT from the OFF text: a
#: fault, not an operator act).
UNREADABLE_TEXT = (
    "Empress_Lovely_Care could not be read — treated as OFF until it resolves; "
    "none of its authorizations apply."
)


# ── fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _hermetic_flag(monkeypatch: pytest.MonkeyPatch):
    """Every test starts from a cold, unbound cache with the env ABSENT.

    Module-level caches leak across tests in one session — the reset is
    mandatory, not hygiene.
    """
    monkeypatch.delenv(ENV_VAR, raising=False)
    monkeypatch.delenv("EMPRESS_LOVELY_CARE", raising=False)
    # The PRE-RENAME names are deleted as well: nothing ambient may arm
    # the flag, and the regression test below sets them EXPLICITLY.
    monkeypatch.delenv("Empress_Love", raising=False)
    monkeypatch.delenv("empress_love", raising=False)
    # The settings-service globals the resolver reads are module-level
    # too — pin them so no neighbour test can leak a tier into this one.
    monkeypatch.setattr(settings_service, "_resolution_snapshot", None)
    monkeypatch.setattr(settings_service, "_last_applied_resolution", None)
    empress_lovely_care.reset_for_tests()
    yield
    empress_lovely_care.reset_for_tests()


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
        assert spec.env_var == "Empress_Lovely_Care"
        assert spec.value_type == "bool"
        assert spec.default is False
        assert spec.requires_restart is False
        assert spec.sensitive is False
        # The boot-fatal landmine class: a config_path that does not
        # resolve on Config raises at EVERY boot inside the Step-3 loop.
        # config_path=None ⇒ DB/ENV-ONLY ⇒ the mutation is skipped.
        assert spec.config_path is None

    def test_module_constants_match_the_registry(self) -> None:
        assert empress_lovely_care.MANAGED_KEY == MANAGED_KEY
        assert empress_lovely_care.ENV_VAR == "Empress_Lovely_Care"
        assert empress_lovely_care.ENV_VAR == MANAGED_KEYS[MANAGED_KEY].env_var


# ── the ladder ───────────────────────────────────────────────────────────


class TestLadder:
    @pytest.mark.asyncio
    async def test_env_true_is_on_from_the_env_tier(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(ENV_VAR, "true")
        empress_lovely_care.bind_settings_service(svc)
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert state.enabled is True
        assert state.source == "env"

    @pytest.mark.asyncio
    async def test_upper_snake_alias_does_not_exist(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``EMPRESS_LOVELY_CARE`` is NOT an alias — the env name is EXACT and the
        resolver reads os.environ VERBATIM."""
        monkeypatch.setenv("EMPRESS_LOVELY_CARE", "true")
        empress_lovely_care.bind_settings_service(svc)
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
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
        empress_lovely_care.bind_settings_service(svc)
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert state.enabled is False
        assert state.source == "default"

    @pytest.mark.asyncio
    async def test_absent_everything_is_off_default(
        self, svc: SettingsService
    ) -> None:
        empress_lovely_care.bind_settings_service(svc)
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert state.enabled is False
        assert state.source == "default"

    @pytest.mark.asyncio
    async def test_db_override_true_is_on_from_the_db_tier(
        self, svc: SettingsService
    ) -> None:
        svc.set_override(MANAGED_KEY, True, updated_by="operator")
        empress_lovely_care.bind_settings_service(svc)
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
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
        empress_lovely_care.bind_settings_service(svc)
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert state.enabled is False
        assert state.source == "db"


# ── the rename regression (the OLD env names arm NOTHING) ─────────────────


@pytest.mark.asyncio
async def test_the_old_env_var_names_arm_nothing(
    svc: SettingsService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The PRE-RENAME env names arm NOTHING — no alias, no twin.

    The OLD names (``Empress_Love`` and ``empress_love``) are set in the
    environment and the NEW variable is ABSENT: the flag must NOT arm and
    the resolved source must NOT be the env tier. The CONTROL leg runs in
    the SAME test and sets the NEW name — so a resolver that ignored the
    env tier entirely cannot pass this test vacuously.

    COUNTER-MUTATION (documented, never committed): re-adding an
    ``Empress_Love`` alias to the resolver's env tier turns this test
    RED — the resolved source becomes ``"env"`` and the flag arms.
    """
    # LEG 1 — the OLD names only.
    monkeypatch.setenv("Empress_Love", "true")
    monkeypatch.setenv("empress_love", "true")
    empress_lovely_care.bind_settings_service(svc)
    state = await empress_lovely_care.is_empress_lovely_care_enabled()
    assert state.source != "env", state
    assert state.enabled is not True, state
    assert state.enabled is False, state

    # CONTROL — the NEW name arms the flag (the env tier wins).
    monkeypatch.setenv("Empress_Lovely_Care", "true")
    empress_lovely_care.invalidate_cache()
    armed = await empress_lovely_care.is_empress_lovely_care_enabled()
    assert armed.source == "env", armed
    assert armed.enabled is True, armed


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
        empress_lovely_care.bind_settings_service(svc)
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            state = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert state.enabled is False
        assert state.source == "unreadable"
        assert state.detail == "RuntimeError"
        rows = _records(caplog, "switch_unreadable")
        assert len(rows) == 1, rows
        # The row is CONTENT-FREE: the type name only — never the message.
        assert rows[0] == "[Empress_Lovely_Care] switch_unreadable RuntimeError"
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
        empress_lovely_care.bind_settings_service(svc)
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            await empress_lovely_care.is_empress_lovely_care_enabled()
            second = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert second.source == "unreadable"
        assert len(_records(caplog, "switch_unreadable")) == 1

    @pytest.mark.asyncio
    async def test_unbound_service_is_unreadable(self) -> None:
        """No bound service ⇒ the state is not readable ⇒ fail closed."""
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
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
        state = empress_lovely_care.cached_flag_state()
        assert state.enabled is False
        assert state.source == "unreadable"
        assert state.detail == "cold"
        # The cache-only read NEVER resolves.
        assert calls == []

    @pytest.mark.asyncio
    async def test_a_consult_populates_the_cache(self, svc: SettingsService) -> None:
        empress_lovely_care.bind_settings_service(svc)
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
        cached = empress_lovely_care.cached_flag_state()
        assert cached == state

    @pytest.mark.asyncio
    async def test_a_warm_cache_serves_without_resolving(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        empress_lovely_care.bind_settings_service(svc)
        await empress_lovely_care.is_empress_lovely_care_enabled()
        calls: list[str] = []
        real_resolve = settings_service.resolve

        def _spy(*args: Any, **kwargs: Any) -> Any:
            calls.append(args[0] if args else "")
            return real_resolve(*args, **kwargs)

        monkeypatch.setattr(settings_service, "resolve", _spy)
        again = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert calls == []
        assert again.source == "default"

    @pytest.mark.asyncio
    async def test_an_override_write_invalidates_the_cache(
        self, svc: SettingsService
    ) -> None:
        empress_lovely_care.bind_settings_service(svc)
        first = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert first.enabled is False
        svc.set_override(MANAGED_KEY, True, updated_by="tester")
        # The write path invalidated the cache (the callback fires on the
        # writer's thread, right after the commit).
        cold = empress_lovely_care.cached_flag_state()
        assert cold.detail == "cold"
        second = await empress_lovely_care.is_empress_lovely_care_enabled()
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
        empress_lovely_care.bind_settings_service(svc)
        await empress_lovely_care.is_empress_lovely_care_enabled()  # the baseline
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            svc.set_override(MANAGED_KEY, True, updated_by="tester")
            await empress_lovely_care.is_empress_lovely_care_enabled()
            armed = _records(caplog, "[Empress_Lovely_Care] ARMED")
            assert len(armed) == 1, armed
            assert armed[0] == "[Empress_Lovely_Care] ARMED source=db subject=tester"
            # A no-op re-read does NOT add a second line.
            await empress_lovely_care.is_empress_lovely_care_enabled()
            assert len(_records(caplog, "[Empress_Lovely_Care] ARMED")) == 1
            assert len(_records(caplog, "[Empress_Lovely_Care] DISARMED")) == 0

    @pytest.mark.asyncio
    async def test_the_disarm_transition_line(
        self,
        svc: SettingsService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        empress_lovely_care.bind_settings_service(svc)
        svc.set_override(MANAGED_KEY, True, updated_by="tester")
        await empress_lovely_care.is_empress_lovely_care_enabled()  # the baseline (ON)
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            svc.clear_override(MANAGED_KEY)
            state = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert state.enabled is False
        disarmed = _records(caplog, "[Empress_Lovely_Care] DISARMED")
        assert len(disarmed) == 1, disarmed
        assert disarmed[0].startswith("[Empress_Lovely_Care] DISARMED source=")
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
        empress_lovely_care.bind_settings_service(svc)
        stale = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert stale.enabled is False
        monkeypatch.setenv(ENV_VAR, "true")
        state = await empress_lovely_care.reverify_at_boot()
        assert state.enabled is True
        assert state.source == "env"
        assert empress_lovely_care.cached_flag_state().enabled is True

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
            state = await empress_lovely_care.reverify_at_boot()
        assert state.enabled is True
        assert state.source == "db"
        armed = _records(caplog, "[Empress_Lovely_Care] ARMED")
        assert len(armed) == 1, armed
        assert armed[0] == "[Empress_Lovely_Care] ARMED source=db subject=boot"

    @pytest.mark.asyncio
    async def test_the_boot_fallback_uses_the_env_tier(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No boot record ⇒ the env/default tiers (no DB tier)."""
        monkeypatch.setenv(ENV_VAR, "true")
        state = await empress_lovely_care.reverify_at_boot()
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
        state = await empress_lovely_care.reverify_at_boot()
        assert state.enabled is False
        assert state.source == "unreadable"


# ── the state callbacks ──────────────────────────────────────────────────


class TestStateCallbacks:
    @pytest.mark.asyncio
    async def test_a_callback_receives_the_new_state(
        self, svc: SettingsService
    ) -> None:
        """The FIRST consult is the silent baseline (0 notifies); the flip
        notifies exactly once, carrying the new (enabled, source) state."""
        seen: list[FlagState] = []
        empress_lovely_care.register_state_callback(seen.append)
        empress_lovely_care.bind_settings_service(svc)
        await empress_lovely_care.is_empress_lovely_care_enabled()  # the silent baseline
        assert seen == [], "the baseline does not notify"
        svc.set_override(MANAGED_KEY, True, updated_by="operator")
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert len(seen) == 1
        assert seen[0] == state
        assert seen[0].enabled is True
        assert seen[0].source == "db"

    @pytest.mark.asyncio
    async def test_a_raising_callback_does_not_break_the_consult(
        self, svc: SettingsService
    ) -> None:
        """The raising callback actually FIRES (baseline → flip) and the
        consult still returns the resolved state — not a vacuous leg."""
        def _boom(state: FlagState) -> None:
            raise RuntimeError("subscriber exploded")

        empress_lovely_care.register_state_callback(_boom)
        empress_lovely_care.bind_settings_service(svc)
        await empress_lovely_care.is_empress_lovely_care_enabled()  # the silent baseline
        svc.set_override(MANAGED_KEY, True, updated_by="operator")
        state = await empress_lovely_care.is_empress_lovely_care_enabled()  # fires _boom (caught)
        assert state.enabled is True
        assert state.source == "db"


# ── the policy constants + the policy text ───────────────────────────────


class TestTransitionNotify:
    """The notify fires ONLY on an OBSERVED TRANSITION.

    A transition is the observed ``(enabled, source)`` PAIR changing vs
    the last observed state — the ``detail`` is NOT part of the test
    (an exception-type flap is not a transition). The FIRST observation
    in the process is the SILENT BASELINE: it records ``_last_observed``
    but does NOT notify (previous is None ⇒ was_transition is False).
    The boot pass notifies explicitly (``reverify_at_boot`` keeps its
    explicit notify on both branches), so a real daemon boot still
    notifies before any consult — production safety preserved.

    WHY IT MATTERS: the notify is what drives the schedule reconcile,
    and the reconcile's FIRST act is another consult. A notify per
    consult would make the reconcile feed itself for as long as the
    flag stays unreadable.

    THE COUNTING CONVENTION (the legs below): the baseline is SILENT,
    so each leg states the TOTAL notifies AFTER the baseline.

    COUNTER-MUTATION (documented, never committed): dropping the
    transition test from ``_record_observation`` — i.e. notifying on
    EVERY consult again — turns
    ``test_fifty_unreadable_consults_cold_start_notify_zero`` RED: 50
    notifies instead of 0 (OBSERVED: 50 notifies, 0 expected). With
    (b) reverted the 50-call schedule test must show 50 tasks.
    """

    @staticmethod
    def _install_toggle(monkeypatch: pytest.MonkeyPatch) -> dict:
        """A resolver that raises while the toggle is BROKEN.

        The unbroken resolve returns the DEFAULT tier (OFF) — the
        "resolved OFF" leg of the contract.
        """
        toggle = {"broken": True}

        def _resolve(*args: Any, **kwargs: Any) -> Any:
            if toggle["broken"]:
                raise RuntimeError("boom")
            return {"value": False, "source": "default"}

        monkeypatch.setattr(settings_service, "resolve", _resolve)
        return toggle

    @pytest.mark.asyncio
    async def test_fifty_unreadable_consults_cold_start_notify_zero(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Cold start: 50 unreadable consults ⇒ ZERO notifies (silent baseline)."""
        seen: list[FlagState] = []
        empress_lovely_care.register_state_callback(seen.append)
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            for _ in range(50):
                state = await empress_lovely_care.is_empress_lovely_care_enabled()
                assert state.source == "unreadable"
                assert state.enabled is False
        assert len(seen) == 0, [s.source for s in seen]
        # The episode's line: ONE content-free row (the log latch holds).
        assert len(_records(caplog, "switch_unreadable")) == 1
        # An UNREADABLE observation is NOT an arm/disarm.
        assert _records(caplog, "[Empress_Lovely_Care] ARMED") == []
        assert _records(caplog, "[Empress_Lovely_Care] DISARMED") == []

    @pytest.mark.asyncio
    async def test_fifty_unreadable_consults_with_a_raising_reader_notify_once(
        self,
        svc: SettingsService,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Baseline consult resolving OFF (silent) → break reader → 50 unreadable ⇒ ONE notify."""
        seen: list[FlagState] = []
        empress_lovely_care.register_state_callback(seen.append)
        empress_lovely_care.bind_settings_service(svc)
        await empress_lovely_care.is_empress_lovely_care_enabled()  # silent baseline resolving OFF
        assert len(seen) == 0, "the baseline is silent"

        def _boom(*args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("boom")

        monkeypatch.setattr(svc, "get_overrides", _boom)
        empress_lovely_care.invalidate_cache()
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            for _ in range(50):
                state = await empress_lovely_care.is_empress_lovely_care_enabled()
                assert state.source == "unreadable"
        assert len(seen) == 1, [s.source for s in seen]
        assert len(_records(caplog, "switch_unreadable")) == 1

    @pytest.mark.asyncio
    async def test_unreadable_then_off_notifies_once(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Unreadable baseline (silent) → resolve OFF ⇒ exactly ONE notify."""
        seen: list[FlagState] = []
        empress_lovely_care.register_state_callback(seen.append)
        toggle = self._install_toggle(monkeypatch)  # starts BROKEN
        empress_lovely_care.bind_settings_service(svc)

        first = await empress_lovely_care.is_empress_lovely_care_enabled()  # silent unreadable baseline
        assert first.source == "unreadable"
        assert len(seen) == 0, "the baseline is silent"

        toggle["broken"] = False
        empress_lovely_care.invalidate_cache()
        second = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert second.source == "default"
        assert len(seen) == 1, [s.source for s in seen]

    @pytest.mark.asyncio
    async def test_off_then_unreadable_notifies_once(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """OFF baseline (silent) → unreadable ⇒ exactly ONE notify."""
        seen: list[FlagState] = []
        empress_lovely_care.register_state_callback(seen.append)
        toggle = self._install_toggle(monkeypatch)
        toggle["broken"] = False  # baseline resolves OFF
        empress_lovely_care.bind_settings_service(svc)

        first = await empress_lovely_care.is_empress_lovely_care_enabled()  # silent OFF baseline
        assert first.source == "default"
        assert len(seen) == 0, "the baseline is silent"

        toggle["broken"] = True
        empress_lovely_care.invalidate_cache()
        second = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert second.source == "unreadable"
        assert len(seen) == 1, [s.source for s in seen]

    @pytest.mark.asyncio
    async def test_the_flap_notifies_three_after_the_baseline(
        self, svc: SettingsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """OFF baseline (silent) → unreadable → OFF → unreadable ⇒ THREE notifies."""
        seen: list[FlagState] = []
        empress_lovely_care.register_state_callback(seen.append)
        toggle = self._install_toggle(monkeypatch)
        toggle["broken"] = False  # baseline resolves OFF
        empress_lovely_care.bind_settings_service(svc)

        await empress_lovely_care.is_empress_lovely_care_enabled()  # silent OFF baseline
        assert len(seen) == 0, "the baseline is silent"

        toggle["broken"] = True
        empress_lovely_care.invalidate_cache()
        await empress_lovely_care.is_empress_lovely_care_enabled()  # unreadable (notify 1)
        toggle["broken"] = False
        empress_lovely_care.invalidate_cache()
        await empress_lovely_care.is_empress_lovely_care_enabled()  # OFF (notify 2)
        toggle["broken"] = True
        empress_lovely_care.invalidate_cache()
        await empress_lovely_care.is_empress_lovely_care_enabled()  # unreadable (notify 3)
        assert len(seen) == 3, [s.source for s in seen]

    @pytest.mark.asyncio
    async def test_an_unreadable_boot_notifies_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The boot's unreadable branch RECORDS the observation AND notifies explicitly."""
        seen: list[FlagState] = []
        empress_lovely_care.register_state_callback(seen.append)

        def _boom(*args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("boom")

        monkeypatch.setattr(
            settings_service, "get_last_applied_resolution", _boom
        )
        boot = await empress_lovely_care.reverify_at_boot()
        assert boot.source == "unreadable"
        assert len(seen) == 1, "the boot notifies explicitly"

        again = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert again.source == "unreadable"
        # The first consult is the silent baseline ⇒ no second notify.
        assert len(seen) == 1, [s.source for s in seen]


class TestPolicy:
    def test_the_policy_constants_are_pinned(self) -> None:
        assert empress_lovely_care.PROMOTE_MAX_PER_6H == 1
        assert empress_lovely_care.PROMOTE_MAX_PER_24H == 2
        assert empress_lovely_care.RESTART_MAX_PER_6H == 1
        assert empress_lovely_care.RESTART_MAX_PER_24H == 2
        assert empress_lovely_care.ENV_ALLOWLIST == ("ENSEMBLE_STAGE_TREE_REPO",)

    def test_render_on_text_is_byte_exact(self) -> None:
        assert empress_lovely_care.render_on_text() == ON_TEXT
        assert empress_lovely_care.render_on_text().endswith("Emperor's act.\n")

    def test_render_off_text_is_byte_exact(self) -> None:
        assert empress_lovely_care.render_off_text() == OFF_TEXT

    def test_render_unreadable_text_is_byte_exact(self) -> None:
        """The UNREADABLE body is DISTINCT from the OFF body."""
        assert empress_lovely_care.render_unreadable_text() == UNREADABLE_TEXT
        # One line, no trailing newline.
        assert not empress_lovely_care.render_unreadable_text().endswith("\n")
        assert "\n" not in empress_lovely_care.render_unreadable_text()
        # The two supersede bodies never overlap.
        assert empress_lovely_care.render_off_text() not in UNREADABLE_TEXT
        assert UNREADABLE_TEXT not in empress_lovely_care.render_off_text()
        assert "render_unreadable_text" in empress_lovely_care.__all__

    def test_the_rendered_numbers_come_from_the_constants(self) -> None:
        """The prose is rendered FROM the constants — a constant change
        moves the text with it."""
        text = empress_lovely_care.render_on_text()
        assert "At most once in 6 hours and twice in 24 hours." in text
        assert "restart the daemon once" in text
        assert "ENSEMBLE_STAGE_TREE_REPO" in text
        assert empress_lovely_care.POLICY_BLOCKS[0] == "## Empress_Lovely_Care"
