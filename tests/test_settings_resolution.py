"""db-backed-settings Phase 4 (t1+t2) — the resolution CENTERPIECE.

Unit tests for the ONE shared tier resolver
(``daemon.services.settings_service.resolve``) and the boot-apply hook
(``apply_db_settings_overrides``) against the Phase-1 implementation.

Ladder under test (BINDING — architecture-recommendation.md)::

    live DB row  >  os.environ[env_var]  >  yaml literal  >  registry default

The acceptance case (a) — the env SHADOWING fix — is authored to MUST-FAIL
against any implementation that derives the env tier from pydantic's env
tier (i.e. from the merged ``Config.limits.llm_concurrency`` field):
``load_config`` passes yaml sections as pydantic INIT KWARGS and init
kwargs beat env vars in pydantic-settings, so while a yaml literal
exists the merged field shows the yaml value (10), never the env value
(7). A resolver reading that field reports ``value=10, source="yaml"``
and this file's shadowing tests fail loud. (Proven on the real
pydantic behavior in the commission evidence; see the shadowing tests
below — the yaml tier here is ALWAYS a hand-built snapshot carrying the
RAW literal, never the merged field.)

Fence discipline (2026-10-12 critical note — zero tolerance): every
temp path is a ``tempfile``/``tmp_path`` artifact under the system temp
dir; ZERO HOME-derived or install-dir paths are resolved; nothing is
removed outside this file's own temp dirs.

Env discipline: ``LIMITS_LLM_CONCURRENCY`` is NOT in the conftest
``clean_env`` tracked set (tests/conftest.py ``_TRACKED_ENV_EXACT`` /
``_TRACKED_ENV_PREFIXES``), so every read of the env tier in this file
goes through an explicit ``monkeypatch.setenv``/``delenv`` — the tier
under test is never ambient.
"""

# WHY this file stays one 1000+-line module: it is the managed-settings
# resolver's SINGLE regression home — the 4-tier ladder (DB > env > yaml
# > default), the boot-apply hook, and the registry census that pins
# every managed key to its default/env var/type. Those legs are one
# contract: a ladder leg is only meaningful next to the tier it outranks
# and next to the census row that keeps the tier's spec honest. Splitting
# the file would scatter the registry census pin and the ladder legs
# across modules, and the ladder would stop reading as a ladder.

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel

from daemon.config import Config
from daemon.models.app_settings import AppSetting
from daemon.services import settings_service
from daemon.services.settings_service import (
    MANAGED_KEYS,
    ManagedKeySpec,
    SettingsService,
    SettingsValidationError,
    UnknownManagedKeyError,
    apply_db_settings_overrides,
    get_last_applied_resolution,
    parse_and_validate,
    resolve,
)

KEY = "limits.llm_concurrency"
SPEC = MANAGED_KEYS[KEY]


# ────────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────────


def _env(monkeypatch: pytest.MonkeyPatch, raw: str | None) -> None:
    """Pin the env tier explicitly (set, or delete when ``raw`` is None)."""
    if raw is None:
        monkeypatch.delenv(SPEC.env_var, raising=False)
    else:
        monkeypatch.setenv(SPEC.env_var, raw)


def _snapshot(
    *,
    default: Any = 10,
    env_value: Any = None,
    yaml_value: Any = None,
    applied_value: Any = None,
) -> dict[str, dict[str, Any]]:
    """Hand-built pristine snapshot — the resolver's ONLY tier input."""
    return {
        KEY: {
            "default": default,
            "env_value": env_value,
            "yaml_value": yaml_value,
            **({"applied_value": applied_value} if applied_value is not None else {}),
        }
    }


def _make_config(llm_concurrency: int = 10, db_path: str = "./data/instances.db") -> Config:
    """A Config with the yaml-literal-equivalent merged in (init kwargs
    beat env in pydantic-settings — exactly the ``load_config`` shape)."""
    return Config(
        limits={"llm_concurrency": llm_concurrency},
        persistence={"db_path": db_path},
    )


def _ensemble_sqlite() -> SimpleNamespace:
    """SQLite-route ensemble config stub (``is_postgres`` is the only read)."""
    return SimpleNamespace(is_postgres=False)


def _seed_rows(db_path: str, rows: list[dict[str, Any]]) -> None:
    """Create the app_settings table + insert rows on a fresh engine."""
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        SQLModel.metadata.create_all(engine, tables=[AppSetting.__table__])
        with Session(engine) as session:
            for row in rows:
                session.add(AppSetting(**row))
            session.commit()
    finally:
        engine.dispose()


def _row(
    value_json: str = "5",
    value_type: str = "int",
    key: str = KEY,
    updated_by: str | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "value_json": value_json,
        "value_type": value_type,
        "updated_by": updated_by,
        "updated_at": "2026-10-18T00:00:00+00:00",
    }


def _spy_bootstrap_engine_dispose(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Wrap ``_build_bootstrap_engine`` so each built engine's ``dispose``
    is recorded. Returns the list of engines disposed (the spy evidence)."""
    disposed: list[Any] = []
    real_build = settings_service._build_bootstrap_engine

    def wrapped(ensemble_config: Any, config: Any):
        engine = real_build(ensemble_config, config)
        real_dispose = engine.dispose

        def _dispose() -> None:
            disposed.append(engine)
            real_dispose()

        engine.dispose = _dispose
        return engine

    monkeypatch.setattr(settings_service, "_build_bootstrap_engine", wrapped)
    return disposed


@pytest.fixture
def svc_engine(tmp_path):
    """Temp-SQLite engine with the app_settings table created
    (CRUD-lane fixture — mirrors the ``settings_engine`` fixture of
    ``tests/test_daemon_settings_api.py``)."""
    engine = create_engine(f"sqlite:///{tmp_path}/svc.db")
    SQLModel.metadata.create_all(engine, tables=[AppSetting.__table__])
    try:
        yield engine
    finally:
        engine.dispose()


# ────────────────────────────────────────────────────────────────────────────
# (a)-(f) — the resolver ladder
# ────────────────────────────────────────────────────────────────────────────


class TestResolverLadder:
    def test_a_env_beats_yaml_literal_shadowing_fix(self, monkeypatch):
        """(a) THE acceptance case: yaml literal 10 present + env 7 → 7/env.

        MUST-FAIL-BY-CONSTRUCTION against a pydantic-env-tier implementation:
        with a yaml literal merged as an init kwarg, pydantic-settings'
        env tier is dead (init kwargs win) — the merged field reads 10.
        Only a resolver reading ``os.environ`` DIRECTLY can report 7/env.
        """
        _env(monkeypatch, "7")
        snap = _snapshot(yaml_value=10, env_value="7")
        result = resolve(KEY, snap)
        assert result["value"] == 7
        assert result["source"] == "env"
        # Tier detail carriage: parsed+validated per tier.
        assert result["env_value"] == 7
        assert result["yaml_value"] == 10
        assert result["db_override"] is None
        assert result["default"] == 10

    def test_a_resolver_reads_live_env_not_snapshot_bookkeeping(self, monkeypatch):
        """(a, unit pin) snapshot bookkeeping says env ABSENT
        (``env_value=None``) WHILE the live env var is SET → the
        resolver reads ``os.environ`` DIRECTLY, not the snapshot
        bookkeeping, and reports the env tier with the PARSED value.
        Must-FAIL against a snapshot-bookkeeping-trusting (or
        pydantic-env-tier) implementation. Boot-level twin:
        ``test_env_beats_yaml_at_boot_the_shadowing_fix``."""
        _env(monkeypatch, "7")
        snap = _snapshot(yaml_value=10, env_value=None)  # bookkeeping: no env
        result = resolve(KEY, snap)
        assert result["source"] == "env"
        assert result["value"] == 7
        assert result["env_value"] == 7
        assert result["yaml_value"] == 10

    def test_b_db_beats_env(self, monkeypatch):
        """(b) override row + env set → db wins (three-POSITIONAL shape)."""
        _env(monkeypatch, "7")
        snap = _snapshot(yaml_value=10, env_value="7")
        result = resolve(KEY, snap, {KEY: 3})
        assert result["value"] == 3
        assert result["source"] == "db"
        assert result["db_override"] == 3
        assert result["env_value"] == 7

    def test_a_new_pool_keys_shadowing_analog(self, monkeypatch):
        """(a, settings-worker-slots D1) shadowing-analog for the two NEW
        pool keys: a yaml literal present + env var set → the resolver reads
        ``os.environ`` DIRECTLY and reports the env tier.

        MUST-FAIL-BY-CONSTRUCTION against any implementation that derives the
        env tier from the merged pydantic field: with a yaml literal merged
        as an init kwarg, pydantic's env tier is dead (init kwargs win) → the
        merged field shows the yaml value. Only a direct ``os.environ`` read
        reports the env value. Registry-driven — no new resolution code.
        """
        monkeypatch.setenv("LIMITS_WORKER_POOL_SIZE", "8")
        monkeypatch.setenv("LIMITS_CHAT_WORKER_POOL_SIZE", "3")
        snap = {
            "limits.worker_pool_size": {
                "default": 5,
                "env_value": "8",
                "yaml_value": 5,
            },
            "limits.chat_worker_pool_size": {
                "default": 2,
                "env_value": "3",
                "yaml_value": 2,
            },
        }
        w = resolve("limits.worker_pool_size", snap)
        assert (w["value"], w["source"]) == (8, "env")
        # The yaml literal that a pydantic-env-tier implementation would
        # wrongly report as the winner:
        assert w["yaml_value"] == 5
        assert w["default"] == 5

        c = resolve("limits.chat_worker_pool_size", snap)
        assert (c["value"], c["source"]) == (3, "env")
        assert c["yaml_value"] == 2
        assert c["default"] == 2

    def test_b_db_overrides_kwarg_shape(self, monkeypatch):
        """(b, deviation cover) the SAME case via the ``db_overrides=``
        keyword form — both invocation shapes must behave identically."""
        _env(monkeypatch, "7")
        result = resolve(KEY, _snapshot(yaml_value=10), db_overrides={KEY: 4})
        assert result["value"] == 4
        assert result["source"] == "db"

    def test_c_yaml_tier_wins_when_no_env_no_row(self, monkeypatch):
        """(c) no env, no row → the RAW yaml literal wins."""
        _env(monkeypatch, None)
        result = resolve(KEY, _snapshot(yaml_value=10))
        assert result["value"] == 10
        assert result["source"] == "yaml"
        assert result["yaml_value"] == 10
        assert result["env_value"] is None
        assert result["db_override"] is None

    def test_c_two_positional_shape_still_works(self, monkeypatch):
        """(c, deviation cover) two-positional call (no third arg) — the
        pre-deviation call shape must keep working (db tier simply absent)."""
        _env(monkeypatch, None)
        result = resolve(KEY, _snapshot(yaml_value=8))
        assert result["value"] == 8
        assert result["source"] == "yaml"

    def test_d_default_tier_when_nothing_set(self, monkeypatch):
        """(d) nothing set → registry default, source="default".

        This is the case that bans deriving the yaml tier from the
        pydantic-merged Config field: a default-only install cannot be
        distinguished from a yaml literal by the merged field, and such
        an implementation would mis-report source="yaml" here.
        """
        _env(monkeypatch, None)
        snap = _snapshot(yaml_value=None)
        result = resolve(KEY, snap)
        assert result["value"] == SPEC.default == 10
        assert result["source"] == "default"
        assert result["yaml_value"] is None
        assert result["env_value"] is None

    def test_d_default_tier_with_empty_or_missing_snapshot(self, monkeypatch):
        """(d) empty snapshot dict / None snapshot — same default tier."""
        _env(monkeypatch, None)
        for snap in ({}, None):
            result = resolve(KEY, snap)
            assert result["source"] == "default"
            assert result["value"] == 10

    def test_e_invalid_db_values_skipped_lower_tier_wins(self, monkeypatch):
        """(e) invalid DB values (0 → range fail, "junk" → parse fail)
        never win; the env tier below them does."""
        _env(monkeypatch, "7")
        snap = _snapshot(yaml_value=10, env_value="7")
        for bad in (0, "junk"):
            result = resolve(KEY, snap, {KEY: bad})
            assert result["source"] == "env", f"bad db value {bad!r} must be skipped"
            assert result["value"] == 7
            # An invalid tier never renders its detail field either.
            assert result["db_override"] is None

    def test_e_invalid_env_value_skipped_yaml_wins(self, monkeypatch, caplog):
        _env(monkeypatch, "junk")
        with caplog.at_level(logging.WARNING, logger="daemon.services.settings_service"):
            result = resolve(KEY, _snapshot(yaml_value=10))
        assert result["source"] == "yaml"
        assert result["value"] == 10
        assert result["env_value"] is None
        # Tier-skip observability: one WARNING carrying key + env-var
        # name + failure class (parse).
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        msg = warnings[0].getMessage()
        assert KEY in msg and SPEC.env_var in msg and "failed parse" in msg

    def test_e_invalid_yaml_value_skipped_default_wins(self, monkeypatch, caplog):
        _env(monkeypatch, None)
        with caplog.at_level(logging.WARNING, logger="daemon.services.settings_service"):
            result = resolve(KEY, _snapshot(yaml_value=0))
        assert result["source"] == "default"
        assert result["value"] == 10
        assert result["yaml_value"] is None
        # Tier-skip observability: one WARNING carrying key + tier name
        # + failure class (validation — ge=1).
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        msg = warnings[0].getMessage()
        assert KEY in msg and "yaml tier" in msg and "failed validation" in msg

    def test_e_bool_never_smuggles_through_int_tiers(self, monkeypatch):
        """Strictness pin: JSON ``true`` must not parse as int 1."""
        _env(monkeypatch, None)
        result = resolve(KEY, _snapshot(yaml_value=None), {KEY: True})
        assert result["source"] == "default"
        assert result["db_override"] is None

    def test_f_unknown_key_refused_by_resolver(self):
        with pytest.raises(UnknownManagedKeyError):
            resolve("nope.not_managed", _snapshot())

    def test_f_unknown_key_refused_by_service(self, svc_engine):
        """(f) the registry gate spans the service CRUD too."""
        service = SettingsService(svc_engine)
        with pytest.raises(UnknownManagedKeyError):
            service.set_override("nope.not_managed", 5)
        with pytest.raises(UnknownManagedKeyError):
            service.clear_override("nope.not_managed")


class TestParseAndValidate:
    """The ONE validation truth — mirrors the pydantic Field exactly."""

    def test_int_accepts_int_and_clean_string(self):
        assert parse_and_validate(SPEC, 5)[0] is True
        assert parse_and_validate(SPEC, "5")[1] == 5

    def test_int_rejects_bool_float_and_junk(self):
        for raw in (True, 7.5, "junk", None):
            ok, _v, failure_class, _d = parse_and_validate(SPEC, raw)
            assert ok is False, raw
            assert failure_class in ("parse", "validation")

    def test_range_ge1(self):
        ok, _v, failure_class, _d = parse_and_validate(SPEC, 0)
        assert ok is False
        assert failure_class == "validation"
        ok, value, _c, _d = parse_and_validate(SPEC, 1)
        assert ok is True and value == 1


# ────────────────────────────────────────────────────────────────────────────
# SettingsService CRUD on temp SQLite (registry gate + row round-trip)
# ────────────────────────────────────────────────────────────────────────────


class TestSettingsServiceCrud:
    def test_round_trip_set_get_clear(self, svc_engine):
        service = SettingsService(svc_engine)
        assert service.get_overrides() == {}
        service.set_override(KEY, 6, updated_by="operator-cli")
        assert service.get_overrides() == {KEY: 6}
        assert service.clear_override(KEY) is True
        assert service.get_overrides() == {}
        assert service.clear_override(KEY) is False  # idempotent

    def test_set_override_rejects_invalid_values(self, svc_engine):
        service = SettingsService(svc_engine)
        for bad in (0, "junk", True):
            with pytest.raises(SettingsValidationError):
                service.set_override(KEY, bad)
        assert service.get_overrides() == {}  # nothing written

    def test_empty_actor_string_normalized_to_null(self, svc_engine):
        """``updated_by=""`` → NULL row (never the empty string)."""
        SettingsService(svc_engine).set_override(KEY, 6, updated_by="")
        with Session(svc_engine) as session:
            row = session.get(AppSetting, KEY)
            assert row is not None
            assert row.updated_by is None

    def test_unregistered_row_skipped_with_warning(self, svc_engine, tmp_path, caplog):
        """Direct-DB tampering guard: unregistered row never surfaces."""
        _seed_rows(str(tmp_path / "svc.db"), [_row(key="evil.freeform")])
        with caplog.at_level(logging.WARNING, logger="daemon.services.settings_service"):
            overrides = SettingsService(svc_engine).get_overrides()
        assert overrides == {}
        assert any(
            "unregistered app_settings row" in r.getMessage() for r in caplog.records
        )

    @pytest.mark.parametrize(
        ("value_json", "expected_marker"),
        [
            ("0", "failed validation"),  # range failure (ge=1)
            ('"junk"', "failed parse"),  # undecodable-as-int value
        ],
    )
    def test_invalid_row_skipped_with_class_specific_error_log(
        self, svc_engine, tmp_path, caplog, value_json, expected_marker
    ):
        """(e, row-level) an invalid row is skipped with its CLASS-specific
        ERROR log and lets lower tiers win (one row per key — PK)."""
        _seed_rows(str(tmp_path / "svc.db"), [_row(value_json=value_json)])
        with caplog.at_level(logging.ERROR, logger="daemon.services.settings_service"):
            overrides = SettingsService(svc_engine).get_overrides()
        assert overrides == {}
        joined = " ".join(r.getMessage() for r in caplog.records)
        assert expected_marker in joined
        assert "lower tier wins" in joined


# ────────────────────────────────────────────────────────────────────────────
# (bootstrap-read) — apply_db_settings_overrides on temp SQLite
# ────────────────────────────────────────────────────────────────────────────


class TestBootstrapApply:
    def test_seeded_row_mutates_config_and_carries_applied_value(self, tmp_path, monkeypatch):
        """Temp SQLite seeded row → the returned Config carries the override
        at EXACTLY the attribute chain ``InstanceManager.__init__`` reads
        (``daemon/manager.py`` —
        ``asyncio.Semaphore(config.limits.llm_concurrency)``)."""
        _env(monkeypatch, None)
        db_path = str(tmp_path / "boot.db")
        _seed_rows(db_path, [_row(value_json="5")])
        config = _make_config(llm_concurrency=10, db_path=db_path)

        disposed = _spy_bootstrap_engine_dispose(monkeypatch)
        returned, snapshot = apply_db_settings_overrides(
            config, _ensemble_sqlite(), raw_yaml_limits={"llm_concurrency": 10}
        )

        assert returned is config  # same object, mutated in place
        # The exact value InstanceManager.__init__ would read:
        assert config.limits.llm_concurrency == 5
        # Snapshot carriage: {default, env_value, yaml_value, applied_value}
        assert snapshot[KEY] == {
            "default": 10,
            "env_value": None,
            "yaml_value": 10,
            "applied_value": 5,
        }
        # The throwaway engine serves the boot read ONLY — disposed on success.
        assert len(disposed) == 1

    def test_env_beats_yaml_at_boot_the_shadowing_fix(self, tmp_path, monkeypatch):
        """Boot-apply end of the (a) acceptance: with a yaml literal merged
        into the Config (init kwargs — env dead in pydantic) AND the env var
        set, boot-apply assigns the ENV winner, not the yaml literal."""
        _env(monkeypatch, "7")
        db_path = str(tmp_path / "boot.db")
        config = _make_config(llm_concurrency=10, db_path=db_path)  # "yaml literal" 10

        apply_db_settings_overrides(
            config, _ensemble_sqlite(), raw_yaml_limits={"llm_concurrency": 10}
        )

        assert config.limits.llm_concurrency == 7  # env applied over yaml
        # (accepted deviation: boot-apply assigns the resolved winner for
        # EVERY managed key, not only DB-present ones)

    def test_yaml_literal_applied_when_no_env_no_row(self, tmp_path, monkeypatch):
        _env(monkeypatch, None)
        db_path = str(tmp_path / "boot.db")
        config = _make_config(llm_concurrency=10, db_path=db_path)
        _returned, snapshot = apply_db_settings_overrides(
            config, _ensemble_sqlite(), raw_yaml_limits={"llm_concurrency": 10}
        )
        assert config.limits.llm_concurrency == 10
        assert snapshot[KEY]["applied_value"] == 10
        assert snapshot[KEY]["yaml_value"] == 10

    def test_default_only_install_reports_default_tier(self, tmp_path, monkeypatch):
        """No env, no row, no yaml literal → applied=default, snapshot
        yaml_value ABSENT (never derived from the merged field)."""
        _env(monkeypatch, None)
        db_path = str(tmp_path / "boot.db")
        config = _make_config(llm_concurrency=10, db_path=db_path)
        _returned, snapshot = apply_db_settings_overrides(
            config, _ensemble_sqlite(), raw_yaml_limits=None
        )
        assert snapshot[KEY]["yaml_value"] is None
        assert snapshot[KEY]["applied_value"] == 10
        assert config.limits.llm_concurrency == 10

    def test_missing_table_first_boot_config_unchanged_no_raise(
        self, tmp_path, monkeypatch, caplog
    ):
        """Load-bearing on EVERY first boot: the read runs BEFORE
        create_all / the SQLite runner — missing table = no overrides."""
        _env(monkeypatch, None)
        db_path = str(tmp_path / "fresh.db")  # exists only as a path — no tables
        create_engine(f"sqlite:///{db_path}").dispose()
        config = _make_config(llm_concurrency=10, db_path=db_path)

        with caplog.at_level(logging.INFO, logger="daemon.services.settings_service"):
            returned, snapshot = apply_db_settings_overrides(
                config, _ensemble_sqlite(), raw_yaml_limits=None
            )

        assert returned is config
        assert config.limits.llm_concurrency == 10  # unchanged
        assert snapshot[KEY]["applied_value"] == 10
        assert any("app_settings table absent" in r.getMessage() for r in caplog.records)

    def test_dead_engine_read_failure_config_unchanged_error_dispose(
        self, tmp_path, monkeypatch, caplog
    ):
        """Dead-engine path: the read fails AFTER the engine is built →
        Config unchanged (no env/yaml set → literally unchanged), ERROR
        log naming the fallback (lower tiers), and the finally-dispose
        STILL ran on the failure path."""
        _env(monkeypatch, None)
        db_path = str(tmp_path / "boot.db")
        config = _make_config(llm_concurrency=10, db_path=db_path)

        disposed = _spy_bootstrap_engine_dispose(monkeypatch)

        def _boom(session: Any) -> dict:
            raise RuntimeError("simulated dead database")

        monkeypatch.setattr(settings_service, "_read_managed_rows", _boom)
        with caplog.at_level(logging.ERROR, logger="daemon.services.settings_service"):
            returned, snapshot = apply_db_settings_overrides(
                config, _ensemble_sqlite(), raw_yaml_limits=None
            )

        assert returned is config
        assert config.limits.llm_concurrency == 10  # unchanged
        errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
        assert any(
            "boot read failed" in m and "fail-open" in m and "lower tiers" in m for m in errors
        )
        # finally-dispose fired on the FAILURE path too.
        assert len(disposed) == 1

    def test_dead_engine_still_applies_lower_tiers(self, tmp_path, monkeypatch):
        """Fail-open proof: with the DB read dead, the env tier below it
        still applies (the ladder keeps resolving down the tiers)."""
        _env(monkeypatch, "7")
        db_path = str(tmp_path / "boot.db")
        config = _make_config(llm_concurrency=10, db_path=db_path)

        def _boom(session: Any) -> dict:
            raise RuntimeError("simulated dead database")

        monkeypatch.setattr(settings_service, "_read_managed_rows", _boom)
        apply_db_settings_overrides(
            config, _ensemble_sqlite(), raw_yaml_limits={"llm_concurrency": 10}
        )
        assert config.limits.llm_concurrency == 7  # env tier applied despite dead DB

    def test_engine_build_failure_config_unchanged_no_raise(
        self, tmp_path, monkeypatch, caplog
    ):
        """Worst-case failure: the engine cannot even be built → no engine
        to dispose, Config unchanged (fail-open), ERROR logged."""
        _env(monkeypatch, None)
        db_path = str(tmp_path / "boot.db")
        config = _make_config(llm_concurrency=10, db_path=db_path)

        def _unbuildable(ensemble_config: Any, cfg: Any):
            raise OSError("simulated unwritable data dir")

        monkeypatch.setattr(settings_service, "_build_bootstrap_engine", _unbuildable)
        with caplog.at_level(logging.ERROR, logger="daemon.services.settings_service"):
            returned, snapshot = apply_db_settings_overrides(
                config, _ensemble_sqlite(), raw_yaml_limits=None
            )

        assert returned is config
        assert config.limits.llm_concurrency == 10
        assert any("boot read failed" in r.getMessage() for r in caplog.records)
        assert snapshot[KEY]["applied_value"] == 10

    @pytest.mark.parametrize(
        ("value_json", "expected_marker"),
        [
            ("0", "failed validation"),
            ('"junk"', "failed parse"),
        ],
    )
    def test_invalid_row_at_boot_skips_to_lower_tier_with_error(
        self, tmp_path, monkeypatch, caplog, value_json, expected_marker
    ):
        """(e, boot-level) a seeded invalid row is skipped with its
        class-specific ERROR log; the env tier below it is applied."""
        _env(monkeypatch, "7")
        db_path = str(tmp_path / "boot.db")
        _seed_rows(db_path, [_row(value_json=value_json)])
        config = _make_config(llm_concurrency=10, db_path=db_path)

        with caplog.at_level(logging.ERROR, logger="daemon.services.settings_service"):
            _returned, snapshot = apply_db_settings_overrides(
                config, _ensemble_sqlite(), raw_yaml_limits={"llm_concurrency": 10}
            )

        assert config.limits.llm_concurrency == 7  # env tier won over the bad row
        assert snapshot[KEY]["applied_value"] == 7
        joined = " ".join(r.getMessage() for r in caplog.records)
        assert expected_marker in joined


# ────────────────────────────────────────────────────────────────────────────
# Snapshot module-global — ONE storage (accepted deviation pin)
# ────────────────────────────────────────────────────────────────────────────


class TestSnapshotSingleStorage:
    def test_router_setter_delegates_to_service_module_global(self, monkeypatch):
        """The router's setter/getter delegate to the service module's
        module-global — there is exactly ONE copy of the snapshot."""
        from daemon.routers import settings as routers_settings

        monkeypatch.setattr(settings_service, "_resolution_snapshot", None)
        snap = _snapshot(applied_value=7)
        routers_settings.set_settings_resolution_snapshot(snap)
        assert settings_service.get_settings_resolution_snapshot() == snap
        # And the router getter reads the same storage back.
        assert routers_settings.get_settings_resolution_snapshot() == snap

    def test_snapshot_getter_none_when_never_set(self, monkeypatch):
        monkeypatch.setattr(settings_service, "_resolution_snapshot", None)
        assert settings_service.get_settings_resolution_snapshot() is None


# ────────────────────────────────────────────────────────────────────────────
# Managed-key consistency + fail-soft boot apply (v0.31.9 commission)
# ────────────────────────────────────────────────────────────────────────────


class TestManagedKeysConsistency:
    """Every registry entry must be internally consistent with the live
    Config model: config-backed entries resolve to a SCALAR leaf; opted-out
    (DB/ENV-only) entries declare config_path=None explicitly."""

    def test_every_entry_is_consistent(self):
        # RE-BASELINED 19 → 22 (Engine Arc P6, T6.3 census ceremony — tree
        # truth at d46798327). Drift citation: the tool-usage-metrics P1
        # lane (commit 49f5e9c1d, ancestor of this pin's base) added THREE
        # managed keys — limits.tool_usage_collection_enabled,
        # limits.metrics_tool_usage_enabled and
        # limits.tool_usage_digest_seeding_enabled — and the pin was never
        # advanced (base literal 17 + 2 decision-module entries = the old
        # 19; tree literal 20 + the same 2 = 22). ``len(MANAGED_KEYS)`` is
        # the authoritative census; this pin now tracks it.
        # RE-BASELINED 22 → 25 (the pok-write-gate functional-gate fix
        # round, 2026-11-24): the lane's three ManagedKeySpecs ARE the
        # feature — pok_gate.semantic_enforcement, pok_gate.softmax_
        # tightening and pok_gate.merge_policy (the gate's DB-backed
        # switch family, settings_service.py). The consistency pin is a
        # registry tracker and follows the registry; this is a plain pin
        # update in its own revertable commit.
        # RE-BASELINED 25 → 26 (records-capacity, 2026-11-30): ONE new
        # config-backed ManagedKeySpec —
        # limits.pok_active_cap_per_project (the POK per-project ACTIVE
        # admission cap raised 1024 → 2048 as a managed setting; the
        # worker_pool_size pattern). Plain registry-tracker update.
        # MINOR-4 (review polish): full key-set pin — the set assertion
        # below subsumes the count, but the count is retained as a
        # quick sanity check. Pin is now a full key-set pin (review
        # MINOR-4), not just a count.
        # RE-BASELINED 26 → 27 (background-admission threshold,
        # bg-claim-gate-parity, 2026-12-08): ONE new DB/ENV-ONLY
        # ManagedKeySpec — limits.background_admission_bound (the
        # BACKGROUND lane's admission threshold; config_path=None, so
        # there is NO backing Config field and the yaml tier is absent).
        # Plain registry-tracker update.
        # RE-BASELINED 27 → 29 (chat-bound instance lifecycle, Phase 2,
        # 2026-12-13): TWO new DB/ENV-ONLY ManagedKeySpecs —
        # instance_supersession_enabled (the act switch) and
        # instance_supersession_read_error_mode (the read-error lever),
        # both config_path=None (no backing Config field, no yaml tier).
        # Plain registry-tracker update — the census follows the registry.
        # RE-BASELINED 27 → 32 (system-disk-metric-alert, disk-watchdog
        # DATA lane, 2026-12-13): FIVE new config-backed ManagedKeySpecs —
        # limits.disk_watchdog_mount / _cap_ratio / _caution_bytes /
        # _relay_ratio / _sample_interval_s (the worker_pool_size
        # chain shape: daemon.constants default → LimitsConfig Field →
        # registry spec). Plain registry-tracker update.
        # RE-BASELINED 32 → 33 (system-disk-metric-alert, disk-watchdog
        # CORE-SERVICE lane, 2026-12-13): ONE more config-backed
        # ManagedKeySpec — limits.disk_watchdog_sustain_s (the
        # evaluator's two-sample sustain window; same chain shape).
        # Plain registry-tracker update.
        # MERGE 2026-12-15 (giter, keep-both): both re-baselines compose —
        # 27 + 2 (supersession) + 6 (disk-watchdog) = 35. Verified by the
        # ManagedKeySpec( call-site census: latest 29, lane 33, merged 35.
        # RE-PINNED 35 -> 43 (commission disk-cleanup-v2): the R7 seven
        # trigger-matrix watchdogs keys (critical_sustain_s, min_spacing_s,
        # backoff_base_s, backoff_cap_s, noop_threshold_bytes,
        # owner_notice_enabled, owner_size_floor_bytes) and R10's
        # deleted_open_alert_bytes. Plain registry-tracker update.
        # RE-PINNED 43 -> 44 (commission pok-store-tooling): the POK family
        # admission bound is now a managed key (limits.pok_family_max).
        # Plain registry-tracker update.
        # RE-PINNED 44 -> 45 (S2, the legacy-QA-template conversion
        # kill switch): ONE new config-backed ManagedKeySpec —
        # services.legacy_qa_template_conversion_enabled (the S2
        # operator kill switch; its own ``services`` raw-yaml section
        # accessor). Plain registry-tracker update.
        # RE-PINNED 45 -> 46 (commission adaptive-team, the expert-team
        # fence): ONE new DB/ENV-ONLY ManagedKeySpec —
        # the retired fence key (the "expert team is manual-only"
        # override; config_path=None, so there is NO backing Config field
        # and no yaml tier; default True = the fence is ARMED). Plain
        # registry-tracker update — the census follows the registry.
        # RE-PINNED 46 -> 45 (2026-12-25 Emperor retraction: the
        # expert-team dispatch gate was withdrawn; the retirement is
        # policy-only). Plain registry-tracker update — the census
        # follows the registry.
        # PRE-EXISTING RED (wave 1, CLOSED by wave 2): this pin was RED
        # at the clean tip (46 != 45) and stayed red through wave 1
        # (47 != 45) — its exact key-SET pin lacked BOTH
        # ``limits.disk_watchdog_stage_tree_repo`` (the 46th key, added by
        # the disk-watchdog lane) and ``empress_lovely_care.enabled`` (the 47th,
        # the Empress_Lovely_Care flag added by wave 1). The wave-1 handoff
        # recorded it as a pre-existing red to be closed by wave 2; this
        # re-pin adds both keys and moves the count 45 -> 47. Plain
        # registry-tracker update — the census follows the registry.
        assert len(MANAGED_KEYS) == 47
        EXPECTED_MANAGED_KEYS = frozenset({
            "decision_global_enabled",
            "decision_seam_snapshot_l3_selection_enabled",
            "decision_seam_snapshot_l3_selection_stage",
            "empress_lovely_care.enabled",
            "instance_supersession_enabled",
            "instance_supersession_read_error_mode",
            "limits.background_admission_bound",
            "limits.chart_render_concurrency",
            "limits.chat_worker_pool_size",
            "limits.checkpoint_pool_max_size",
            "limits.checkpoint_pool_timeout_s",
            "limits.disk_watchdog_backoff_base_s",
            "limits.disk_watchdog_backoff_cap_s",
            "limits.disk_watchdog_cap_ratio",
            "limits.disk_watchdog_caution_bytes",
            "limits.disk_watchdog_critical_sustain_s",
            "limits.disk_watchdog_deleted_open_alert_bytes",
            "limits.disk_watchdog_min_spacing_s",
            "limits.disk_watchdog_mount",
            "limits.disk_watchdog_noop_threshold_bytes",
            "limits.disk_watchdog_owner_notice_enabled",
            "limits.disk_watchdog_owner_size_floor_bytes",
            "limits.disk_watchdog_relay_ratio",
            "limits.disk_watchdog_sample_interval_s",
            "limits.disk_watchdog_stage_tree_repo",
            "limits.disk_watchdog_sustain_s",
            "limits.instance_cache_max_entries",
            "limits.instance_cache_ttl_hours",
            "limits.llm_concurrency",
            "limits.manager_pool_size",
            "limits.metrics_cardinality_cap",
            "limits.metrics_census_interval_s",
            "limits.metrics_enabled",
            "limits.metrics_sampler_interval_s",
            "limits.metrics_scrape_interval_hint_s",
            "limits.metrics_textfile_dir",
            "limits.metrics_tool_usage_enabled",
            "limits.pok_active_cap_per_project",
            "limits.pok_family_max",
            "limits.tool_usage_collection_enabled",
            "limits.tool_usage_digest_seeding_enabled",
            "limits.worker_pool_size",
            "pok_gate.merge_policy",
            "pok_gate.semantic_enforcement",
            "pok_gate.softmax_tightening",
            "services.legacy_qa_template_conversion_enabled",
            "wedge_notice_emission_enabled",
        })
        assert set(MANAGED_KEYS) == EXPECTED_MANAGED_KEYS
        config = Config()
        for key, spec in MANAGED_KEYS.items():
            if spec.config_path is None:
                # Explicit opt-out: DB/ENV-only, no backing Config field.
                assert spec.config_path is None, key
                continue
            # config-backed: _get_config_value must succeed and yield a
            # scalar leaf (not a section root / BaseModel / dict).
            from daemon.services.settings_service import _get_config_value

            value = _get_config_value(config, spec.config_path)
            assert isinstance(value, (int, float, bool, str, type(None))), (
                f"{key}: config_path {spec.config_path!r} resolves to "
                f"{type(value).__name__}, not a scalar leaf"
            )
            # type coherence with the spec's value_type (loose: pydantic may
            # type a 0/1 switch as bool while the registry uses int).
            if spec.value_type in ("int", "bool"):
                assert isinstance(value, (int, bool)), key
            elif spec.value_type == "float":
                assert isinstance(value, (int, float)) and not isinstance(value, bool), key
            elif spec.value_type == "str":
                assert isinstance(value, str), key

    def test_wedge_key_is_explicitly_opted_out(self):
        spec = MANAGED_KEYS["wedge_notice_emission_enabled"]
        assert spec.config_path is None
        assert spec.value_type == "bool"
        assert spec.default is True
        assert spec.requires_restart is False


class TestFailSoftBootApply:
    """apply_db_settings_overrides must never abort boot on a bad key/row."""

    def _boot(self, tmp_path, monkeypatch, rows, raw_yaml=None, extra_specs=None):
        import os
        from sqlalchemy import create_engine
        from sqlmodel import SQLModel, Session
        from daemon.config import Config
        from daemon.models.app_settings import AppSetting

        db = str(tmp_path / "failsoft.db")
        for f in (db, db + "-wal", db + "-shm"):
            try:
                os.remove(f)
            except FileNotFoundError:
                pass
        eng = create_engine(f"sqlite:///{db}")
        SQLModel.metadata.create_all(eng, tables=[AppSetting.__table__])
        with Session(eng) as s:
            for r in rows:
                s.add(AppSetting(**r))
            s.commit()
        eng.dispose()

        if extra_specs:
            for k, v in extra_specs.items():
                monkeypatch.setitem(settings_service.MANAGED_KEYS, k, v)

        config = Config(
            limits={"llm_concurrency": 10, "worker_pool_size": 5},
            persistence={"db_path": db},
        )
        import types

        returned, snapshot = apply_db_settings_overrides(
            config, types.SimpleNamespace(is_postgres=False),
            raw_yaml_limits=raw_yaml or {"llm_concurrency": 10, "worker_pool_size": 5},
        )
        return returned, snapshot, config

    def test_unknown_key_row_skipped_valid_override_applies(self, tmp_path, monkeypatch, caplog):
        from daemon.models.app_settings import AppSetting  # noqa: F401
        import logging

        rows = [
            {"key": "smoke_unknown_legacy_key", "value_json": "true", "value_type": "bool",
             "updated_at": "2026-01-01T00:00:00+00:00"},
            {"key": "limits.worker_pool_size", "value_json": "7", "value_type": "int",
             "updated_at": "2026-01-01T00:00:00+00:00"},
        ]
        with caplog.at_level(logging.WARNING, logger="daemon.services.settings_service"):
            returned, snapshot, config = self._boot(tmp_path, monkeypatch, rows)
        assert config.limits.worker_pool_size == 7
        assert "smoke_unknown_legacy_key" not in snapshot
        assert any("unregistered app_settings row" in r.getMessage() for r in caplog.records)

    def test_wrong_path_nonexistent_attr_skipped(self, tmp_path, monkeypatch, caplog):
        import logging

        rows = [
            {"key": "limits.worker_pool_size", "value_json": "7", "value_type": "int",
             "updated_at": "2026-01-01T00:00:00+00:00"},
        ]
        bad = ManagedKeySpec(
            key="bad.nonexistent", config_path="does.not.exist",
            env_var="BAD_NONEXISTENT", value_type="int", default=1,
        )
        with caplog.at_level(logging.WARNING, logger="daemon.services.settings_service"):
            returned, snapshot, config = self._boot(
                tmp_path, monkeypatch, rows, extra_specs={"bad.nonexistent": bad}
            )
        assert config.limits.worker_pool_size == 7
        assert snapshot["bad.nonexistent"]["applied_value"] is None
        assert any("boot apply skipped" in r.getMessage() for r in caplog.records)

    def test_wrong_path_section_root_skipped(self, tmp_path, monkeypatch, caplog):
        import logging

        rows = [
            {"key": "limits.worker_pool_size", "value_json": "7", "value_type": "int",
             "updated_at": "2026-01-01T00:00:00+00:00"},
            {"key": "bad.sectionroot", "value_json": "9", "value_type": "int",
             "updated_at": "2026-01-01T00:00:00+00:00"},
        ]
        bad = ManagedKeySpec(
            key="bad.sectionroot", config_path="limits",
            env_var="BAD_SECTIONROOT", value_type="int", default=1,
        )
        with caplog.at_level(logging.WARNING, logger="daemon.services.settings_service"):
            returned, snapshot, config = self._boot(
                tmp_path, monkeypatch, rows, extra_specs={"bad.sectionroot": bad}
            )
        assert config.limits.worker_pool_size == 7
        assert snapshot["bad.sectionroot"]["applied_value"] is None
        assert any("boot apply skipped" in r.getMessage() for r in caplog.records)

    def test_bad_db_value_skipped_falls_back(self, tmp_path, monkeypatch, caplog):
        import logging

        rows = [
            {"key": "limits.worker_pool_size", "value_json": '"junk"', "value_type": "int",
             "updated_at": "2026-01-01T00:00:00+00:00"},
        ]
        with caplog.at_level(logging.ERROR, logger="daemon.services.settings_service"):
            returned, snapshot, config = self._boot(tmp_path, monkeypatch, rows)
        # bad row skipped -> default 5 stays
        assert config.limits.worker_pool_size == 5
        res = get_last_applied_resolution()
        assert res["limits.worker_pool_size"]["source"] != "db"
        assert any("failed parse" in r.getMessage() for r in caplog.records)

    def test_resolver_failure_isolated_per_key_boot_never_aborts(
        self, tmp_path, monkeypatch, caplog
    ):
        """NEW-1 regression: a RAISING resolver for one key must NOT abort
        boot.

        The D12 closure stored ``resolutions[key] = None`` when resolve()
        raised; the tail call ``set_last_applied_resolution(resolutions)``
        does ``dict(v)`` per entry -> TypeError -> the boot-crash class
        RETURNS. This test forces resolve() to raise for exactly one key
        and asserts:
          * apply_db_settings_overrides does NOT raise,
          * the failed key is skipped (applied_value None, NOT counted as
            applied in the "applied N db override(s)" summary),
          * a WARNING was logged carrying the key name,
          * the OTHER valid override still applied,
          * the published resolution record holds a DICT (never None).
        """
        import logging

        real_resolve = settings_service.resolve

        def _boom(key, *args, **kwargs):
            if key == "limits.worker_pool_size":
                raise RuntimeError("synthetic resolver failure")
            return real_resolve(key, *args, **kwargs)

        monkeypatch.setattr(settings_service, "resolve", _boom)

        rows = [
            {"key": "limits.worker_pool_size", "value_json": "7", "value_type": "int",
             "updated_at": "2026-01-01T00:00:00+00:00"},
            {"key": "limits.llm_concurrency", "value_json": "5", "value_type": "int",
             "updated_at": "2026-01-01T00:00:00+00:00"},
            {"key": "limits.chat_worker_pool_size", "value_json": "3", "value_type": "int",
             "updated_at": "2026-01-01T00:00:00+00:00"},
        ]
        with caplog.at_level(logging.INFO, logger="daemon.services.settings_service"):
            returned, snapshot, config = self._boot(tmp_path, monkeypatch, rows)

        # 1. no raise (the call above returned normally)
        assert returned is config
        # 2. the failed key is skipped
        assert snapshot["limits.worker_pool_size"]["applied_value"] is None
        # 3. the OTHER valid override still applied (key BEFORE the failing one)
        assert config.limits.llm_concurrency == 5
        # S2: a key ordered AFTER the failing key must also be processed -
        # proves loop continuation directly.
        assert config.limits.chat_worker_pool_size == 3
        # 4. a WARNING carrying the key name was logged
        warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert any("limits.worker_pool_size" in m and "boot apply skipped" in m
                   for m in warnings), warnings
        # 5. the failed key is NOT counted as applied (only llm_concurrency)
        summary = [m for m in warnings if "db override(s)" in m]
        infos = [r.getMessage() for r in caplog.records
                 if r.levelno == logging.INFO and "db override(s)" in r.getMessage()]
        assert any("applied 2 db override(s)" in m for m in infos), infos
        # 6. the published resolution record holds a DICT, never None
        res = get_last_applied_resolution()
        assert res is not None
        assert isinstance(res["limits.worker_pool_size"], dict)
        # F10: the failed key carries applied=False (never a truthy record)
        assert res["limits.worker_pool_size"].get("applied") is False

    def test_config_backed_env_winner_no_false_dbenvonly_line(
        self, tmp_path, monkeypatch, caplog
    ):
        """G2-REG: a config-backed key whose winning tier is env must NOT
        emit the 'DB/env-only key (no Config field)' line (that line is
        reserved for opted-out, config_path=None keys like wedge). The
        correct tier-wins line must appear instead."""
        import logging
        import os

        monkeypatch.setenv("LIMITS_WORKER_POOL_SIZE", "9")
        rows = []  # no DB row -> env tier wins
        with caplog.at_level(logging.INFO, logger="daemon.services.settings_service"):
            returned, snapshot, config = self._boot(tmp_path, monkeypatch, rows)
        msgs = [r.getMessage() for r in caplog.records]
        # no false DB/env-only line for the config-backed key
        assert not any(
            "limits.worker_pool_size" in m and "DB/env-only key (no Config field)" in m
            for m in msgs
        ), msgs
        # the correct tier-wins line does appear
        assert any(
            "limits.worker_pool_size" in m and "env tier wins" in m for m in msgs
        ), msgs
        assert config.limits.worker_pool_size == 9

    def test_wedge_key_db_row_present_false(self, tmp_path, monkeypatch, caplog):
        import logging

        rows = [
            {"key": "wedge_notice_emission_enabled", "value_json": "false",
             "value_type": "bool", "updated_at": "2026-01-01T00:00:00+00:00"},
        ]
        with caplog.at_level(logging.WARNING, logger="daemon.services.settings_service"):
            returned, snapshot, config = self._boot(tmp_path, monkeypatch, rows)
        res = get_last_applied_resolution()
        assert res["wedge_notice_emission_enabled"]["source"] == "db"
        assert res["wedge_notice_emission_enabled"]["value"] is False
        assert snapshot["wedge_notice_emission_enabled"]["applied_value"] is False
        # No bogus yaml dict-parse warning
        assert not any("cannot parse" in r.getMessage() and "as bool" in r.getMessage()
                       for r in caplog.records)

    def test_wedge_key_db_row_present_true(self, tmp_path, monkeypatch, caplog):
        import logging

        rows = [
            {"key": "wedge_notice_emission_enabled", "value_json": "true",
             "value_type": "bool", "updated_at": "2026-01-01T00:00:00+00:00"},
        ]
        with caplog.at_level(logging.WARNING, logger="daemon.services.settings_service"):
            returned, snapshot, config = self._boot(tmp_path, monkeypatch, rows)
        res = get_last_applied_resolution()
        assert res["wedge_notice_emission_enabled"]["value"] is True

    def test_wedge_key_db_row_absent(self, tmp_path, monkeypatch, caplog):
        import logging

        with caplog.at_level(logging.WARNING, logger="daemon.services.settings_service"):
            returned, snapshot, config = self._boot(tmp_path, monkeypatch, [])
        res = get_last_applied_resolution()
        assert res["wedge_notice_emission_enabled"]["source"] == "default"
        assert res["wedge_notice_emission_enabled"]["value"] is True
        assert not any("cannot parse" in r.getMessage() for r in caplog.records)


# ────────────────────────────────────────────────────────────────────────────
# pok-store-tooling (2026-12-19) — the POK family cap as a managed setting
# ────────────────────────────────────────────────────────────────────────────


POK_FAMILY_KEY = "limits.pok_family_max"
POK_FAMILY_SPEC = MANAGED_KEYS[POK_FAMILY_KEY]


class TestPokFamilyCapManagedSetting:
    """``limits.pok_family_max`` — the pok-store-tooling managed key:
    registry default, model default and the module constant stay in
    LOCKSTEP; the ladder resolves an override; range/type validation
    refuses junk.

    This leg exercises ``resolve()`` ONLY. End-to-end admission wiring
    (POKService carrying the resolved bound) is covered by
    ``tests/unit/services/test_pok_family_cap_setting_unit.py``."""

    def test_lockstep_default_is_6(self):
        """The three default-tier truths agree on 6: the registry spec,
        the live Config model, and the module constant
        (``pok_service.POK_FAMILY_MAX``, the constructor fallback).

        The default was raised 4 → 6 by the 2026-12-19 front-door
        ruling (ADJ 1) — the trio moves in LOCKSTEP, so this pin
        catches any one-sided move."""
        from daemon.services.pok_service import POK_FAMILY_MAX

        assert POK_FAMILY_SPEC.default == 6
        assert Config().limits.pok_family_max == 6
        assert POK_FAMILY_MAX == 6

    def test_registry_spec_shape_mirrors_the_active_cap_key(self):
        """The key is config-backed, int, ge=1, restart-required,
        non-sensitive — the pok_active_cap_per_project pattern."""
        assert POK_FAMILY_SPEC.config_path == POK_FAMILY_KEY
        assert POK_FAMILY_SPEC.env_var == "LIMITS_POK_FAMILY_MAX"
        assert POK_FAMILY_SPEC.value_type == "int"
        assert POK_FAMILY_SPEC.ge == 1
        assert POK_FAMILY_SPEC.requires_restart is True
        assert POK_FAMILY_SPEC.sensitive is False
        assert POK_FAMILY_SPEC.description

    def test_db_override_resolves_to_9(self, monkeypatch):
        """A DB override of 9 wins the ladder (db > env > yaml >
        default). 9 is deliberately NOT the default — an override that
        merely equals the default would not prove the db tier."""
        monkeypatch.delenv(POK_FAMILY_SPEC.env_var, raising=False)
        snap = {
            POK_FAMILY_KEY: {
                "default": 6,
                "env_value": None,
                "yaml_value": None,
            }
        }
        result = resolve(POK_FAMILY_KEY, snap, {POK_FAMILY_KEY: 9})
        assert result["value"] == 9
        assert result["source"] == "db"

    def test_env_override_resolves_when_no_db_row(self, monkeypatch):
        """The ENV tier (2nd of 4) wins when no DB row exists."""
        monkeypatch.setenv(POK_FAMILY_SPEC.env_var, "7")
        snap = {
            POK_FAMILY_KEY: {
                "default": 6,
                "env_value": 7,
                "yaml_value": None,
            }
        }
        result = resolve(POK_FAMILY_KEY, snap)
        assert result["value"] == 7
        assert result["source"] == "env"

    def test_default_tier_resolves_to_6(self, monkeypatch):
        """The DEFAULT tier (4th and last): no DB row, no env, no yaml."""
        monkeypatch.delenv(POK_FAMILY_SPEC.env_var, raising=False)
        snap = {
            POK_FAMILY_KEY: {
                "default": 6,
                "env_value": None,
                "yaml_value": None,
            }
        }
        result = resolve(POK_FAMILY_KEY, snap)
        assert result["value"] == 6
        assert result["source"] == "default"

    @pytest.mark.parametrize("bad", [0, -1, "not-an-int", 1.5, True, None])
    def test_out_of_range_and_type_junk_refused(self, bad):
        """ge=1 + int type validation refuse 0, negatives and non-ints
        (bool included); None is refused at parse time."""
        ok, _value, failure_class, _detail = parse_and_validate(POK_FAMILY_SPEC, bad)
        assert ok is False
        assert failure_class in ("parse", "validation")


# ────────────────────────────────────────────────────────────────────────────
# records-capacity (2026-11-30) — the POK active cap as a managed setting
# ────────────────────────────────────────────────────────────────────────────


POK_CAP_KEY = "limits.pok_active_cap_per_project"
POK_CAP_SPEC = MANAGED_KEYS[POK_CAP_KEY]


class TestPokActiveCapManagedSetting:
    """``limits.pok_active_cap_per_project`` — the records-capacity
    managed key: registry default, model default and the pack-pinned
    module constant stay in LOCKSTEP; the ladder resolves an override;
    range/type validation refuses junk.

    This leg exercises ``resolve()`` ONLY — the registry/resolver
    layer. End-to-end admission wiring (POKService carrying the
    resolved cap) is covered by
    ``tests/unit/services/test_pok_service_unit.py``
    (``TestEffectiveActiveCapOverride``, ~:511+)."""

    def test_lockstep_default_is_2048(self):
        """The three default-tier truths agree on 2048: the registry
        spec, the live Config model, and the pack-pinned module
        constant (``pok_service.POK_ACTIVE_CAP_PER_PROJECT``)."""
        from daemon.services.pok_service import POK_ACTIVE_CAP_PER_PROJECT

        assert POK_CAP_SPEC.default == 2048
        assert Config().limits.pok_active_cap_per_project == 2048
        assert POK_ACTIVE_CAP_PER_PROJECT == 2048

    def test_registry_spec_shape_mirrors_the_pool_keys(self):
        """The key is config-backed, int, ge=1, restart-required,
        non-sensitive — the worker_pool_size pattern."""
        assert POK_CAP_SPEC.config_path == POK_CAP_KEY
        assert POK_CAP_SPEC.env_var == "LIMITS_POK_ACTIVE_CAP_PER_PROJECT"
        assert POK_CAP_SPEC.value_type == "int"
        assert POK_CAP_SPEC.ge == 1
        assert POK_CAP_SPEC.requires_restart is True
        assert POK_CAP_SPEC.sensitive is False

    def test_db_override_resolves_to_1500(self, monkeypatch):
        """A DB override of 1500 wins the ladder (db > env > yaml >
        default). This leg calls resolve() only; the value the admission
        wiring receives end-to-end is verified in
        tests/unit/services/test_pok_service_unit.py
        (TestEffectiveActiveCapOverride)."""
        monkeypatch.delenv(POK_CAP_SPEC.env_var, raising=False)
        snap = {
            POK_CAP_KEY: {
                "default": 2048,
                "env_value": None,
                "yaml_value": None,
            }
        }
        result = resolve(POK_CAP_KEY, snap, {POK_CAP_KEY: 1500})
        assert result["value"] == 1500
        assert result["source"] == "db"

    def test_env_override_resolves_when_no_db_row(self, monkeypatch):
        """The ENV tier (2nd of 4: DB > env > yaml > default).

        With NO DB row for the key, the env var wins the ladder. This leg
        proves the env tier is consulted on its own — the db leg above
        proves the db tier OUTRANKS it.
        """
        monkeypatch.setenv(POK_CAP_SPEC.env_var, "3000")
        snap = {
            POK_CAP_KEY: {
                "default": 2048,
                "env_value": 3000,
                "yaml_value": None,
            }
        }
        result = resolve(POK_CAP_KEY, snap)
        assert result["value"] == 3000
        assert result["source"] == "env"

    def test_default_tier_resolves_to_2048(self, monkeypatch):
        """The DEFAULT tier (4th and last of 4: DB > env > yaml > default).

        With no DB row, no env var and no yaml literal, the registry
        default wins — the floor of the ladder.
        """
        monkeypatch.delenv(POK_CAP_SPEC.env_var, raising=False)
        snap = {
            POK_CAP_KEY: {
                "default": 2048,
                "env_value": None,
                "yaml_value": None,
            }
        }
        result = resolve(POK_CAP_KEY, snap)
        assert result["value"] == 2048
        assert result["source"] == "default"

    @pytest.mark.parametrize("bad", [0, -1, "not-an-int", 1.5, True, None])
    def test_out_of_range_and_type_junk_refused(self, bad):
        """ge=1 + int type validation refuse 0, negatives and non-ints
        (bool included — it never smuggles through an int tier); None is
        refused at parse time (cannot parse NoneType as int)."""
        ok, _value, failure_class, _detail = parse_and_validate(POK_CAP_SPEC, bad)
        assert ok is False
        assert failure_class in ("parse", "validation")


# ────────────────────────────────────────────────────────────────────────────
# S2 — the legacy-QA-template conversion kill switch (KS-a)
# ────────────────────────────────────────────────────────────────────────────


QA_KEY = "services.legacy_qa_template_conversion_enabled"
QA_SPEC = MANAGED_KEYS[QA_KEY]


def _qa_snapshot(*, default=True, env_value=None, yaml_value=None):
    return {
        QA_KEY: {
            "default": default,
            "env_value": env_value,
            "yaml_value": yaml_value,
        }
    }


class TestLegacyConversionKillSwitch:
    """KS-a: the ladder (DB override > env > yaml > default) + the
    ``requires_restart`` REPORTED flag + the default-ON posture."""

    def test_ks_a_the_registry_entry_exists_and_mirrors_the_config_field(self):
        assert QA_SPEC.config_path == "services.legacy_qa_template_conversion_enabled"
        assert QA_SPEC.value_type == "bool"
        assert QA_SPEC.default is True
        # The env var uses the section's EXISTING prefix (SEC-N6).
        assert QA_SPEC.env_var == "SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED"
        # requires_restart is REPORTED (the PUT persists the DB override
        # immediately; the running seam keeps the boot value).
        assert QA_SPEC.requires_restart is True

    def test_ks_a_the_config_field_defaults_to_true(self):
        from daemon.config import Config

        config = Config()
        assert config.services.legacy_qa_template_conversion_enabled is True

    def test_ks_a_a_db_override_beats_the_env_var(self, monkeypatch):
        """The DB row is the TOP tier — the env var cannot beat it."""
        monkeypatch.setenv(
            "SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED", "true"
        )
        snap = _qa_snapshot(default=True, env_value="true", yaml_value=None)
        result = resolve(QA_KEY, snap, {QA_KEY: False})
        assert result["value"] is False
        assert result["source"] == "db"

    def test_ks_a_the_env_var_beats_the_yaml_literal(self, monkeypatch):
        monkeypatch.setenv(
            "SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED", "false"
        )
        snap = _qa_snapshot(default=True, env_value="false", yaml_value=True)
        result = resolve(QA_KEY, snap)
        assert result["value"] is False
        assert result["source"] == "env"

    def test_ks_a_the_yaml_literal_beats_the_default(self, monkeypatch):
        monkeypatch.delenv(
            "SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED", raising=False
        )
        snap = _qa_snapshot(default=True, env_value=None, yaml_value=False)
        result = resolve(QA_KEY, snap)
        assert result["value"] is False
        assert result["source"] == "yaml"

    def test_ks_a_the_default_tier_is_true(self, monkeypatch):
        monkeypatch.delenv(
            "SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED", raising=False
        )
        snap = _qa_snapshot(default=True, env_value=None, yaml_value=None)
        result = resolve(QA_KEY, snap)
        assert result["value"] is True
        assert result["source"] == "default"

    def test_ks_a_the_yaml_tier_reads_the_services_section(self, monkeypatch):
        """SEC-N6: the yaml tier is NOT the limits section — the key's own
        ``services`` section accessor feeds it."""
        from daemon.services import settings_service as ss

        monkeypatch.setattr(
            "daemon.config.raw_yaml_services",
            lambda: {"legacy_qa_template_conversion_enabled": False},
        )
        assert ss._raw_yaml_leaf(None, QA_SPEC) is False

    def test_ks_a_a_missing_services_section_is_an_absent_yaml_tier(
        self, monkeypatch
    ):
        from daemon.services import settings_service as ss

        monkeypatch.setattr(
            "daemon.config.raw_yaml_services", lambda: None
        )
        assert ss._raw_yaml_leaf(None, QA_SPEC) is None
