"""Unit tests for provenance-aware postgres resolution (g8-precedence).

Pure: no database, no network, no credentials. Env vars are set to scratch
names only.
"""
import os

import pytest

from daemon.ensemble_config import (
    EnsembleConfig,
    PostgresConfig,
    ResolvedPostgres,
    POSTGRES_FIELD_ENV_NAMES,
    explicit_postgres_fields,
    resolve_postgres_settings,
    resolved_postgres_db_name,
)


def _clean_env(monkeypatch):
    for name in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                 "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_URL",
                 "ENSEMBLE_POSTGRES_ENV_OVERRIDE"):
        monkeypatch.delenv(name, raising=False)


def _config(**pg_overrides):
    pg = PostgresConfig(**pg_overrides)
    return EnsembleConfig(database="postgres", postgres=pg)


# ---------------------------------------------------------------------------
# (a) explicit wins
# ---------------------------------------------------------------------------
def test_explicit_config_wins_over_ambient(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_DB", "ensemble_prod")
    cfg = _config(db="ensemble_dev")  # non-default => explicit
    r = resolve_postgres_settings(cfg)
    assert r.db == "ensemble_dev"
    assert r.sources["db"] == "config"
    # resolved name view agrees
    assert resolved_postgres_db_name(cfg) == "ensemble_dev"


# ---------------------------------------------------------------------------
# (b) absent falls back to env
# ---------------------------------------------------------------------------
def test_absent_default_falls_back_to_env(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_DB", "ensemble_prod")
    cfg = _config(db="ensemble")  # default => absent
    r = resolve_postgres_settings(cfg)
    assert r.db == "ensemble_prod"
    assert r.sources["db"] == "env"


# ---------------------------------------------------------------------------
# (e) live shape: all-defaults + ambient == ambient
# ---------------------------------------------------------------------------
def test_live_shape_all_defaults_resolves_to_ambient(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_HOST", "10.44.0.2")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_DB", "ensemble_prod")
    monkeypatch.setenv("POSTGRES_USER", "ensemble")
    monkeypatch.setenv("POSTGRES_PASSWORD", "secret")
    cfg = _config()  # all defaults
    r = resolve_postgres_settings(cfg)
    assert r.host == "10.44.0.2"
    assert r.port == 5432
    assert r.db == "ensemble_prod"
    assert r.user == "ensemble"
    assert r.password == "secret"


# ---------------------------------------------------------------------------
# (c) fence direction: explicit prod + ambient dev -> resolved prod -> refuse
# ---------------------------------------------------------------------------
def test_fence_direction_explicit_prod_ambient_dev_refuses(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_DB", "ensemble_dev")
    # patch identity to non-live
    monkeypatch.setattr("daemon.tools.upgrade_tools._self_env_marker", lambda: "sandbox")
    monkeypatch.setattr("daemon.tools.upgrade_tools._self_env_source", lambda: "auto")
    cfg = _config(db="ensemble_prod", host="127.0.0.1", user="u", password="p")
    assert resolved_postgres_db_name(cfg) == "ensemble_prod"
    from daemon.ensemble_config import assert_prod_dsn_sanctioned
    import pytest as _pytest
    with _pytest.raises(SystemExit) as exc:
        assert_prod_dsn_sanctioned(cfg)
    assert exc.value.code == 78


# ---------------------------------------------------------------------------
# (d) POSTGRES_URL honored only when nothing explicit
# ---------------------------------------------------------------------------
def test_postgres_url_honored_when_no_explicit(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_URL", "postgresql://u:p@h:5432/d")
    cfg = _config()  # all defaults => no explicit
    from daemon.persistence import _build_pg_connection_string
    assert _build_pg_connection_string(cfg) == "postgresql://u:p@h:5432/d"


def test_postgres_url_ignored_when_explicit(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_URL", "postgresql://u:p@h:5432/d")
    cfg = _config(db="ensemble_dev")  # explicit
    from daemon.persistence import _build_pg_connection_string
    result = _build_pg_connection_string(cfg)
    assert result != "postgresql://u:p@h:5432/d"
    assert "ensemble_dev" in result


# ---------------------------------------------------------------------------
# override opt-in
# ---------------------------------------------------------------------------
def test_override_env_owns_explicit_field(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("ENSEMBLE_POSTGRES_ENV_OVERRIDE", "db")
    monkeypatch.setenv("POSTGRES_DB", "ensemble_prod")
    cfg = _config(db="ensemble_dev")  # explicit, but overridden
    r = resolve_postgres_settings(cfg)
    assert r.db == "ensemble_prod"
    assert r.sources["db"] == "env"


def test_override_absent_env_falls_back_to_config(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("ENSEMBLE_POSTGRES_ENV_OVERRIDE", "db")
    # no POSTGRES_DB
    cfg = _config(db="ensemble_dev")
    r = resolve_postgres_settings(cfg)
    assert r.db == "ensemble_dev"
    assert r.sources["db"] == "config"


# ---------------------------------------------------------------------------
# explicit_postgres_fields helper
# ---------------------------------------------------------------------------
def test_explicit_fields_detection(monkeypatch):
    _clean_env(monkeypatch)
    cfg = _config(host="db.internal", port=5433, db="mydb", user="myuser", password="secret")
    assert explicit_postgres_fields(cfg) == {"host", "port", "db", "user", "password"}
    cfg2 = _config()  # all defaults
    assert explicit_postgres_fields(cfg2) == set()


# ---------------------------------------------------------------------------
# sources dict shape
# ---------------------------------------------------------------------------
def test_sources_keys(monkeypatch):
    _clean_env(monkeypatch)
    cfg = _config()
    r = resolve_postgres_settings(cfg)
    assert set(r.sources.keys()) == set(POSTGRES_FIELD_ENV_NAMES.keys())
    assert isinstance(r, ResolvedPostgres)


# ---------------------------------------------------------------------------
# get_postgres_url uses resolver
# ---------------------------------------------------------------------------
def test_get_postgres_url_explicit_wins(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_DB", "ensemble_prod")
    cfg = _config(db="ensemble_dev")
    url = cfg.get_postgres_url()
    assert "ensemble_dev" in url
    assert "ensemble_prod" not in url


# ---------------------------------------------------------------------------
# host/port/user/password explicit/absent
# ---------------------------------------------------------------------------
def test_host_absent_falls_back(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_HOST", "envhost")
    cfg = _config()  # host default localhost => absent
    r = resolve_postgres_settings(cfg)
    assert r.host == "envhost"
    assert r.sources["host"] == "env"


def test_host_explicit_wins(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_HOST", "envhost")
    cfg = _config(host="cfghost")  # explicit
    r = resolve_postgres_settings(cfg)
    assert r.host == "cfghost"
    assert r.sources["host"] == "config"


def test_password_empty_is_absent(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_PASSWORD", "envpw")
    cfg = _config(password="")  # empty => absent
    r = resolve_postgres_settings(cfg)
    assert r.password == "envpw"
    assert r.sources["password"] == "env"
