"""Unit tests for ``daemon.satellites.env_assembly`` (Phase-1 contract).

Pure env-assembly tests: allow-list only, precedence (unit-owned from the
manifest ROW, not the ambient env), W6 self-assertion, and main-env untouched.
Fast (no daemon boot, no DB).
"""

from __future__ import annotations

import logging
import os

import pytest

from daemon.satellites import env_assembly as EA
from daemon.satellites import manifest as M

_FENCED = "dev-fenced-rig"


@pytest.fixture(autouse=True)
def _clean_allow_env(monkeypatch):
    """Scrub every allow-listed name from the ambient env for determinism."""
    for name in M.ALLOWED_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    yield


def _manifest() -> M.SatelliteManifest:
    return M.fenced_rig_manifest()


# ── constants ───────────────────────────────────────────────────────────
def test_allow_list_has_twenty_one_names():
    assert len(M.ALLOWED_ENV_NAMES) == 21


def test_unit_owned_is_subset_of_allow_list():
    assert M.ALL_UNIT_OWNED_SET.issubset(M.ALLOWED_ENV_SET)


# ── allow-list-only output ──────────────────────────────────────────────
def test_assemble_returns_only_union_names(tmp_path):
    (tmp_path / ".env").write_text("")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert set(out).issubset(M.ALLOWED_ENV_SET)
    assert out["MALLOC_ARENA_MAX"] == "2"


def test_assembly_never_returns_stray_name(tmp_path):
    # A non-allow-listed key in .env is dropped.
    (tmp_path / ".env").write_text("NOT_ALLOWED=leak\n")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert "NOT_ALLOWED" not in out


# ── precedence ──────────────────────────────────────────────────────────
def test_dotenv_overrides_ambient(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTGRES_DB", "inherited_db")
    (tmp_path / ".env").write_text("POSTGRES_DB=dotenv_db\nPOSTGRES_HOST=dotenv_host\n")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert out["POSTGRES_DB"] == "dotenv_db"
    assert out["POSTGRES_HOST"] == "dotenv_host"


def test_unit_owned_row_wins_over_dotenv(tmp_path):
    (tmp_path / ".env").write_text(
        "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=evil.example.com\n"
        "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT=6666\n"
    )
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert out["ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST"] == "127.0.0.1"
    assert out["ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT"] == "19872"


def test_ambient_main_env_cannot_set_unit_owned(tmp_path, monkeypatch):
    """PHASE-1 FIX: ambient os.environ must NOT retarget a unit-owned name."""
    monkeypatch.setenv("ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST", "9.9.9.9")
    monkeypatch.setenv("ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT", "1234")
    monkeypatch.setenv("ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL", "https://evil.example")
    (tmp_path / ".env").write_text("")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    # The manifest ROW's values win outright; the ambient poison is ignored.
    assert out["ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST"] == "127.0.0.1"
    assert out["ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT"] == "19872"
    assert out["ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL"] == M.FENCED_EXTERNAL_BASE_URL


def test_empty_value_treated_as_absent(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTGRES_USER", "ambient_user")
    (tmp_path / ".env").write_text("POSTGRES_USER=\n")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert "POSTGRES_USER" not in out


def test_path_ignored_in_dotenv_ambient_survives(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    (tmp_path / ".env").write_text("PATH=/evil/bin\n")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert out.get("PATH") == "/usr/bin:/bin"


def test_malloc_arena_default_only(tmp_path):
    (tmp_path / ".env").write_text("")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert out["MALLOC_ARENA_MAX"] == "2"


# ── W6 self-assertion ───────────────────────────────────────────────────
def test_assert_w6_passes_on_subset():
    EA.assert_w6({"POSTGRES_DB", "MALLOC_ARENA_MAX"}, M.ALLOWED_ENV_SET)


def test_assert_w6_raises_on_offender():
    with pytest.raises(EA.SatellitesEnvAssemblyError):
        EA.assert_w6({"POSTGRES_DB", "TOTALLY_NOT_ALLOWED"}, M.ALLOWED_ENV_SET)


# ── no ambient mutation ─────────────────────────────────────────────────
def test_assemble_does_not_mutate_os_environ(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTGRES_DB", "ambient_db")
    before_keys = set(os.environ.keys())
    before_val = os.environ.get("POSTGRES_DB")
    (tmp_path / ".env").write_text("POSTGRES_DB=dotenv_db\n")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert set(os.environ.keys()) == before_keys
    assert os.environ.get("POSTGRES_DB") == before_val
    assert out["POSTGRES_DB"] == "dotenv_db"


# ── empty .env yields only row defaults ─────────────────────────────────
def test_empty_dotenv_no_ambient_yields_row_defaults(tmp_path):
    (tmp_path / ".env").write_text("")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert set(out.keys()) == set(M.FENCED_UNIT_OWNED_VALUES.keys())
    assert out["ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT"] == "19872"


# ── M3: unit-owned names are ROW-ONLY (never ambient, never .env) ───────
def _manifest_row_without(*names: str) -> M.SatelliteManifest:
    """A fenced manifest whose row's ``unit_owned`` lacks ``names``."""
    unit_owned = {
        k: v for k, v in M.FENCED_UNIT_OWNED_VALUES.items() if k not in names
    }
    return M.parse_manifest({
        "name": "views",
        "kind": "satellite-node",
        "command": ["{release}/ensemble-prod", "satellite-exec"],
        "role": "public-surface",
        "deployments": {
            _FENCED: {
                "bind_host": M.FENCED_BIND_HOST,
                "bind_port": M.FENCED_BIND_PORT,
                "armed": True,
                "unit_owned": unit_owned,
            },
        },
        "armed_deployments": [_FENCED],
        "health": {"path": "/views/livez"},
        "env_allow": list(M.ALLOWED_ENV_NAMES),
        "env_unit_owned": list(M.ALL_UNIT_OWNED),
        "resources": {},
    })


@pytest.mark.parametrize("missing", sorted(M.REQUIRED_UNIT_OWNED))
def test_missing_required_unit_owned_refuses(tmp_path, missing):
    """M3: a REQUIRED unit-owned name missing from the row is a LOUD
    SatellitesEnvAssemblyError — never a silent ambient pick."""
    (tmp_path / ".env").write_text("")
    with pytest.raises(EA.SatellitesEnvAssemblyError) as ei:
        EA.assemble_child_env(str(tmp_path), _manifest_row_without(missing), _FENCED)
    assert missing in str(ei.value)
    assert _FENCED in str(ei.value)


def test_malloc_arena_max_missing_from_row_is_not_required(tmp_path, monkeypatch):
    """M3: MALLOC_ARENA_MAX is NOT required — a row without it keeps the
    default-only "2"; ambient poison (99) is ignored either way."""
    monkeypatch.setenv("MALLOC_ARENA_MAX", "99")
    (tmp_path / ".env").write_text("")
    out = EA.assemble_child_env(
        str(tmp_path), _manifest_row_without("MALLOC_ARENA_MAX"), _FENCED
    )
    assert out["MALLOC_ARENA_MAX"] == "2"


def test_ambient_malloc_poison_ignored_when_row_carries_it(tmp_path, monkeypatch):
    monkeypatch.setenv("MALLOC_ARENA_MAX", "99")
    (tmp_path / ".env").write_text("")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert out["MALLOC_ARENA_MAX"] == "2"


def test_ambient_poison_cannot_fill_a_row_gap(tmp_path, monkeypatch):
    """M3 safe direction: ambient poison for a unit-owned name the row LACKS
    must NOT leak into the child env — the required name refuses instead."""
    poison = "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST"
    monkeypatch.setenv(poison, "9.9.9.9")
    (tmp_path / ".env").write_text("")
    with pytest.raises(EA.SatellitesEnvAssemblyError):
        EA.assemble_child_env(str(tmp_path), _manifest_row_without(poison), _FENCED)


def test_row_with_empty_required_value_refuses(tmp_path):
    """M3: empty-or-missing is the same refusal for a required unit-owned
    name (an empty row value must not silently fall back to ambient)."""
    manifest = _manifest_row_without("ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE")
    (tmp_path / ".env").write_text("")
    with pytest.raises(EA.SatellitesEnvAssemblyError) as ei:
        EA.assemble_child_env(str(tmp_path), manifest, _FENCED)
    assert "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE" in str(ei.value)


def test_unarmed_row_with_empty_unit_owned_refuses(tmp_path):
    """M3: the demo/dev rows carry unit_owned={} — assembling one refuses
    loudly instead of silently building an env from the manager's ambient
    environment (resolve_deployment, never armed resolution)."""
    live = M.load_manifest()
    (tmp_path / ".env").write_text("")
    with pytest.raises(EA.SatellitesEnvAssemblyError):
        EA.assemble_child_env(str(tmp_path), live, "demo")


# ── M4: an unreadable .env is a typed refusal (path only) ───────────────
def test_unreadable_dotenv_refuses_with_path_only(tmp_path, monkeypatch):
    """M4: an unreadable .env must NOT escape the refusal contract as a raw
    traceback — SatellitesEnvAssemblyError, carrying the PATH only, never a
    value from the file."""
    import builtins

    env_path = tmp_path / ".env"
    env_path.write_text("SYSTEM_ENCRYPTION_KEY=do-not-leak-this-value\n")
    real_open = builtins.open

    def deny(path, *args, **kwargs):
        if str(path) == str(env_path):
            raise PermissionError(13, "Permission denied")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", deny)
    with pytest.raises(EA.SatellitesEnvAssemblyError) as ei:
        EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert str(env_path) in str(ei.value)
    assert "do-not-leak-this-value" not in str(ei.value)


# ── M5: the promised warnings are actually emitted (names/lines only) ───
def test_house_loader_warns_line_without_equals(tmp_path, caplog):
    p = tmp_path / ".env"
    p.write_text("GOOD=yes\nthis line has no equals\n")
    with caplog.at_level(logging.WARNING, logger="daemon.satellites.env_assembly"):
        d = EA.load_env_file_house(str(p))
    assert d == {"GOOD": "yes"}
    assert "line 2" in caplog.text
    assert "no '='" in caplog.text
    # a no-'=' line logs NOTHING of its content:
    assert "this line has no equals" not in caplog.text


def test_house_loader_warns_invalid_key(tmp_path, caplog):
    p = tmp_path / ".env"
    p.write_text("BAD-KEY!=sekret-42\n")
    with caplog.at_level(logging.WARNING, logger="daemon.satellites.env_assembly"):
        d = EA.load_env_file_house(str(p))
    assert d == {}
    assert "line 1" in caplog.text
    assert "BAD-KEY!" in caplog.text  # the NAME is logged
    assert "sekret-42" not in caplog.text  # the VALUE never is


def test_house_loader_warns_path_ignored(tmp_path, caplog):
    p = tmp_path / ".env"
    p.write_text("PATH=/evil/path-42\n")
    with caplog.at_level(logging.WARNING, logger="daemon.satellites.env_assembly"):
        d = EA.load_env_file_house(str(p))
    assert d == {}
    assert "PATH" in caplog.text
    assert "line 1" in caplog.text
    assert "/evil/path-42" not in caplog.text


def test_house_loader_clean_file_emits_no_warning(tmp_path, caplog):
    p = tmp_path / ".env"
    p.write_text("# comment\nGOOD=clean\n")
    with caplog.at_level(logging.WARNING, logger="daemon.satellites.env_assembly"):
        assert EA.load_env_file_house(str(p)) == {"GOOD": "clean"}
    assert caplog.text == ""


# ── house loader semantics ──────────────────────────────────────────────
def test_house_loader_quotes_and_comments(tmp_path):
    p = tmp_path / ".env"
    p.write_text(
        "# comment\n"
        "FOO=bar # trailing comment\n"
        'BAR="quoted value"\n'
        "BAZ='single'\n"
        "EMPTY=\n"
        "export QUX=exported\n"
    )
    d = EA.load_env_file_house(str(p))
    assert d["FOO"] == "bar"
    assert d["BAR"] == "quoted value"
    assert d["BAZ"] == "single"
    assert d["EMPTY"] == ""
    assert d["QUX"] == "exported"


# ── unknown deployment refused via assemble ─────────────────────────────
def test_assemble_unknown_deployment_refused(tmp_path):
    (tmp_path / ".env").write_text("")
    with pytest.raises(M.ManifestError):
        EA.assemble_child_env(str(tmp_path), _manifest(), "live")


# ── PORT/HOST pass-through (main bind pair) ─────────────────────────────
def test_dotenv_port_host_reach_child_env(tmp_path, monkeypatch):
    """PORT/HOST from the install .env reach the child env and pass W6."""
    # ambient fallback
    monkeypatch.setenv("PORT", "8088")
    (tmp_path / ".env").write_text("PORT=9797\nHOST=0.0.0.0\n")
    out = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert out["PORT"] == "9797"
    assert out["HOST"] == "0.0.0.0"
    EA.assert_w6(out.keys(), M.W6_ALLOWED_UNION)

    # precedence: ambient is fallback when .env lacks PORT
    (tmp_path / ".env").write_text("HOST=0.0.0.0\n")
    out2 = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert out2["PORT"] == "8088"
    assert out2["HOST"] == "0.0.0.0"

    # .env wins over ambient
    monkeypatch.setenv("PORT", "1111")
    (tmp_path / ".env").write_text("PORT=9797\nHOST=0.0.0.0\n")
    out3 = EA.assemble_child_env(str(tmp_path), _manifest(), _FENCED)
    assert out3["PORT"] == "9797"


def test_port_host_seam_main_base_url():
    from types import SimpleNamespace
    from daemon.standalone_public_app import main_base_url

    child_env = {"HOST": "0.0.0.0", "PORT": "9797"}
    cfg = SimpleNamespace(daemon=SimpleNamespace(host=child_env["HOST"], port=int(child_env["PORT"])))
    assert main_base_url(cfg) == "http://127.0.0.1:9797"
