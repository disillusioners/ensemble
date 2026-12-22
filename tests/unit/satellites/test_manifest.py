"""Unit tests for ``daemon.satellites.manifest`` (D3, plan §6).

Covers: strict parse refusals (unknown/missing key, non-int/out-of-range port,
wrong types, unknown armed row, unknown health key), the two constructors
(production ``load_manifest`` vs ``fenced_rig_manifest``), deployment/armed
resolution, and the legacy constants that must stay importable.
"""

from __future__ import annotations

import pytest

from daemon.satellites import manifest as M


def _minimal_dict() -> dict:
    return {
        "name": "views",
        "kind": "satellite-node",
        "command": ["{release}/ensemble-prod", "satellite-exec"],
        "role": "public-surface",
        "deployments": {
            "rig": {"bind_host": "127.0.0.1", "bind_port": 19872, "armed": True},
        },
        "armed_deployments": ["rig"],
        "health": {"path": "/views/livez"},
        "env_allow": list(M.ALLOWED_ENV_NAMES),
        "env_unit_owned": list(M.ALL_UNIT_OWNED),
        "resources": {"memory_high": "1G"},
    }


# ── legacy constants ────────────────────────────────────────────────────
def test_legacy_allow_constants():
    assert len(M.ALLOWED_ENV_NAMES) == 21
    assert len(M.ALLOWED_ENV_SET) == 21
    assert "PORT" in M.ALLOWED_ENV_SET
    assert "HOST" in M.ALLOWED_ENV_SET
    assert len(M.ALL_UNIT_OWNED) == 8
    assert M.ALL_UNIT_OWNED_SET.issubset(M.ALLOWED_ENV_SET)
    assert M.W6_ALLOWED_UNION == M.ALLOWED_ENV_SET



def test_wrapper_allow_list_parity():
    """PARITY pin: the wrapper's ALLOWED_ENV_NAMES array must equal
    M.ALLOWED_ENV_NAMES element-for-element in order (parsed by line scan,
    never sourced)."""
    import re
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[3]
    wrapper = repo_root / "scripts" / "systemd" / "ensemble-views"
    text = wrapper.read_text()
    # line-scan the array (never source the wrapper)
    in_arr = False
    parsed = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("ALLOWED_ENV_NAMES=("):
            in_arr = True
            continue
        if in_arr:
            if stripped == ")":
                break
            if stripped:
                parsed.append(stripped)
    assert parsed == list(M.ALLOWED_ENV_NAMES), (parsed, list(M.ALLOWED_ENV_NAMES))


def test_legacy_fenced_constants():
    assert M.FENCED_DEPLOYMENT_NAME == "dev-fenced-rig"
    assert M.FENCED_BIND_HOST == "127.0.0.1"
    assert M.FENCED_BIND_PORT == 19872
    assert M.FENCED_DEPLOYMENT.name == "dev-fenced-rig"
    assert M.FENCED_DEPLOYMENT.unit_owned["ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT"] == "19872"


# ── strict parse successes ──────────────────────────────────────────────
def test_parse_minimal_ok():
    m = M.parse_manifest(_minimal_dict())
    assert isinstance(m, M.SatelliteManifest)
    assert m.name == "views"
    assert m.kind == "satellite-node"
    assert m.role == "public-surface"
    assert m.command == ("{release}/ensemble-prod", "satellite-exec")
    assert m.armed_deployments == ("rig",)
    row = m.deployments["rig"]
    assert row.bind_host == "127.0.0.1"
    assert row.bind_port == 19872
    assert row.armed is True
    assert m.health.path == "/views/livez"
    # defaults for unspecified health fields
    assert m.health.attempts == 3
    assert m.health.timeout_s == 2.0
    assert m.health.post_start_wait_s == 60.0


def test_parse_env_unit_owned_as_mapping_yields_names():
    d = _minimal_dict()
    d["env_unit_owned"] = {n: "x" for n in M.ALL_UNIT_OWNED}
    m = M.parse_manifest(d)
    assert set(m.env_unit_owned_names) == set(M.ALL_UNIT_OWNED)


def test_parse_rejects_env_unit_owned_omitting_all_unit_owned_name():
    """The row-only invariant iterates MANIFEST-DECLARED names: a manifest
    omitting one silently reopens the ambient path for it ⇒ refuse at parse."""
    d = _minimal_dict()
    d["env_unit_owned"] = [n for n in M.ALL_UNIT_OWNED if n != "FORWARDED_ALLOW_IPS"]
    with pytest.raises(M.ManifestError) as ei:
        M.parse_manifest(d)
    assert ei.value.reason == "env-unit-owned-incomplete"
    assert "FORWARDED_ALLOW_IPS" in str(ei.value)


def test_built_manifests_satisfy_env_unit_owned_superset():
    for m in (M.load_manifest(), M.fenced_rig_manifest()):
        assert M.ALL_UNIT_OWNED_SET.issubset(set(m.env_unit_owned_names))
        assert set(M.ALL_UNIT_OWNED) == set(m.env_unit_owned_names)


# ── strict parse refusals ───────────────────────────────────────────────
def test_parse_rejects_non_mapping_root():
    with pytest.raises(M.ManifestError):
        M.parse_manifest(["not", "a", "mapping"])


def test_parse_rejects_unknown_top_key():
    d = _minimal_dict()
    d["surprise"] = 1
    with pytest.raises(M.ManifestError):
        M.parse_manifest(d)


def test_parse_rejects_missing_required_key():
    d = _minimal_dict()
    del d["env_allow"]
    with pytest.raises(M.ManifestError):
        M.parse_manifest(d)


@pytest.mark.parametrize("bad_port", ["9850", 9850.5, True, None])
def test_parse_rejects_non_int_port(bad_port):
    d = _minimal_dict()
    d["deployments"]["rig"]["bind_port"] = bad_port
    with pytest.raises(M.ManifestError):
        M.parse_manifest(d)


@pytest.mark.parametrize("bad_port", [0, -1, 65536, 99999])
def test_parse_rejects_out_of_range_port(bad_port):
    d = _minimal_dict()
    d["deployments"]["rig"]["bind_port"] = bad_port
    with pytest.raises(M.ManifestError):
        M.parse_manifest(d)


def test_parse_rejects_non_list_command():
    d = _minimal_dict()
    d["command"] = "not-a-list"
    with pytest.raises(M.ManifestError):
        M.parse_manifest(d)


def test_parse_rejects_unknown_deployment_row_key():
    d = _minimal_dict()
    d["deployments"]["rig"]["colour"] = "blue"
    with pytest.raises(M.ManifestError):
        M.parse_manifest(d)


def test_parse_rejects_armed_unknown_row():
    d = _minimal_dict()
    d["armed_deployments"] = ["ghost"]
    with pytest.raises(M.ManifestError):
        M.parse_manifest(d)


def test_parse_rejects_unknown_health_key():
    d = _minimal_dict()
    d["health"]["bogus"] = 1
    with pytest.raises(M.ManifestError):
        M.parse_manifest(d)


def test_parse_rejects_empty_deployments():
    d = _minimal_dict()
    d["deployments"] = {}
    with pytest.raises(M.ManifestError):
        M.parse_manifest(d)


# ── constructors ────────────────────────────────────────────────────────
def test_load_manifest_arms_live_only():
    m = M.load_manifest()
    assert m.armed_deployments == ("live",)
    assert set(m.deployments) == {"live", "demo", "dev"}
    live = m.deployments["live"]
    assert live.armed is True
    assert live.bind_host == "192.168.1.151"
    assert live.bind_port == 9850
    assert live.unit_owned["ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL"] == "https://view.ensem.dev"
    assert (
        live.unit_owned["FORWARDED_ALLOW_IPS"]
        == "192.168.1.101,192.168.1.102,192.168.1.103,192.168.1.104,192.168.1.105"
    )
    # demo / dev are refusal-table data only
    assert m.deployments["demo"].armed is False
    assert m.deployments["demo"].bind_port == 9851
    assert m.deployments["dev"].armed is False
    assert m.deployments["dev"].bind_port == 9852


def test_fenced_rig_manifest_arms_fenced_row():
    m = M.fenced_rig_manifest()
    assert m.armed_deployments == ("dev-fenced-rig",)
    assert set(m.deployments) == {"dev-fenced-rig"}
    row = m.deployments["dev-fenced-rig"]
    assert row.armed is True
    assert row.bind_host == "127.0.0.1"
    assert row.bind_port == 19872
    assert row.unit_owned["ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE"] == "public-surface"
    assert row.unit_owned["ENSEMBLE_RAM_GUARD"] == "0"
    assert row.unit_owned["MALLOC_ARENA_MAX"] == "2"


# ── resolution ──────────────────────────────────────────────────────────
def test_resolve_deployment_ok_and_unknown():
    m = M.fenced_rig_manifest()
    assert M.resolve_deployment(m, "dev-fenced-rig").bind_port == 19872
    with pytest.raises(M.ManifestError):
        M.resolve_deployment(m, "live")


def test_resolve_armed_deployment_ok():
    m = M.fenced_rig_manifest()
    row = M.resolve_armed_deployment(m, "dev-fenced-rig")
    assert row.bind_port == 19872


def test_resolve_armed_deployment_absent_row():
    m = M.load_manifest()
    with pytest.raises(M.ManifestError) as ei:
        M.resolve_armed_deployment(m, "ghost")
    assert "manifest-row-missing" in str(ei.value)


def test_resolve_armed_deployment_not_armed():
    m = M.load_manifest()
    with pytest.raises(M.ManifestError) as ei:
        M.resolve_armed_deployment(m, "demo")
    assert "deployment-not-armed" in str(ei.value)


def test_resolve_armed_deployment_none_env():
    m = M.load_manifest()
    with pytest.raises(M.ManifestError) as ei:
        M.resolve_armed_deployment(m, None)
    assert "manifest-row-missing" in str(ei.value)


# ── M6: typed reason on ManifestError ───────────────────────────────────
def test_manifest_error_carries_typed_reason_at_raise_sites():
    """M6: every resolution raise site attaches a typed ``reason`` (messages
    unchanged); callers branch on ``exc.reason`` instead of the prefix."""
    m = M.fenced_rig_manifest()
    with pytest.raises(M.ManifestError) as ei:
        M.resolve_deployment(m, "ghost")
    assert ei.value.reason == "deployment-missing"
    assert "unknown deployment" in str(ei.value)  # message kept

    live = M.load_manifest()
    with pytest.raises(M.ManifestError) as ei:
        M.resolve_armed_deployment(live, None)
    assert ei.value.reason == "manifest-row-missing"
    with pytest.raises(M.ManifestError) as ei:
        M.resolve_armed_deployment(live, "ghost")
    assert ei.value.reason == "manifest-row-missing"
    with pytest.raises(M.ManifestError) as ei:
        M.resolve_armed_deployment(live, "demo")
    assert ei.value.reason == "deployment-not-armed"
    assert "not an armed deployment" in str(ei.value)  # message kept


def test_manifest_error_reason_defaults_none_for_parse_failures():
    """Parse failures (not resolution) carry reason=None — the typed codes
    belong to the resolution raise sites only."""
    with pytest.raises(M.ManifestError) as ei:
        M.parse_manifest(["not", "a", "mapping"])
    assert ei.value.reason is None


def test_required_unit_owned_excludes_malloc_arena_max():
    """M3 companion: the required unit-owned set is ALL minus MALLOC_ARENA_MAX
    (which stays default-only "2")."""
    assert "MALLOC_ARENA_MAX" not in M.REQUIRED_UNIT_OWNED
    assert M.REQUIRED_UNIT_OWNED == M.ALL_UNIT_OWNED_SET - {"MALLOC_ARENA_MAX"}
    assert len(M.REQUIRED_UNIT_OWNED) == 7
