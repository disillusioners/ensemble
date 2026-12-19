"""Unit tests for ``daemon.satellites.identity`` — the arming gate.

Every leg and refusal reason is exercised with INJECTED values (no real
``/proc``, no frozen build, no DB, no socket). A valid baseline passes; each
test mutates exactly the leg it targets.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from daemon.satellites import identity as ID
from daemon.satellites import manifest as M

_VER = "v0.32.90"


def _make_install(base: Path, ver: str = _VER) -> tuple[Path, Path]:
    root = base / "install"
    rel = root / "releases" / ver
    rel.mkdir(parents=True)
    exe = rel / "ensemble-prod"
    exe.write_text("")
    # The legit promoted live shape: current -> releases/<ver> == exe.parent.
    os.symlink(rel, root / "current")
    return root.resolve(), exe.resolve()


def _valid(base: Path, **over) -> dict:
    root, exe = _make_install(base)
    kw = dict(
        frozen=True,
        executable=str(exe),
        role_env="main-fenced",
        env_marker="dev-fenced-rig",
        env_source="explicit",
        install_dir=str(root),
        manifest=M.fenced_rig_manifest(),
        main_port=9797,
        platform="linux",
    )
    kw.update(over)
    return kw


# ── baseline ────────────────────────────────────────────────────────────
def test_valid_baseline_arms(tmp_path):
    res = ID.evaluate_arming_gate(**_valid(tmp_path))
    assert res.armed is True
    assert res.reasons == ()
    assert res.env_name == "dev-fenced-rig"
    assert res.env_source == "explicit"
    assert res.release_version == _VER
    assert res.release_dir is not None
    assert res.install_root is not None


# ── leg 1: role ─────────────────────────────────────────────────────────
def test_leg1_public_surface_refuses(tmp_path):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, role_env="public-surface"))
    assert res.armed is False
    assert ID.REASON_ROLE_PUBLIC_SURFACE in res.reasons


@pytest.mark.parametrize("role", ["main-fenced", None])
def test_leg1_non_public_surface_passes(tmp_path, role):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, role_env=role))
    assert ID.REASON_ROLE_PUBLIC_SURFACE not in res.reasons


# ── leg 2: identity ─────────────────────────────────────────────────────
def test_leg2_unresolved_env_refuses(tmp_path):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, env_marker=None, env_source=None))
    assert ID.REASON_ENV_UNRESOLVED in res.reasons
    assert res.env_source == "none"


def test_leg2_derived_live_accepted(tmp_path):
    res = ID.evaluate_arming_gate(
        **_valid(
            tmp_path,
            env_marker="live",
            env_source="derived",
            manifest=M.load_manifest(),
        )
    )
    assert res.armed is True
    assert res.env_source == "derived"


# ── leg 3: install layout ───────────────────────────────────────────────
def test_leg3_missing_install_dir_refuses(tmp_path):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, install_dir=None))
    assert ID.REASON_INSTALL_LAYOUT_MISSING in res.reasons


def test_leg3_dir_without_current_releases_refuses(tmp_path):
    bare = tmp_path / "bare"
    bare.mkdir()
    res = ID.evaluate_arming_gate(**_valid(tmp_path, install_dir=str(bare)))
    assert ID.REASON_INSTALL_LAYOUT_MISSING in res.reasons


# ── leg 4: physical identity (C1) ───────────────────────────────────────
def test_leg4_not_frozen_refuses(tmp_path):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, frozen=False))
    assert ID.REASON_NOT_FROZEN in res.reasons


def test_leg4_exe_not_under_releases_refuses(tmp_path):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, executable="/usr/bin/python3"))
    assert ID.REASON_EXE_NOT_UNDER_RELEASES in res.reasons


def test_leg4_exe_under_other_root_refuses(tmp_path):
    root_a, _ = _make_install(tmp_path / "a")
    _, exe_b = _make_install(tmp_path / "b")
    res = ID.evaluate_arming_gate(
        **_valid(tmp_path / "c", install_dir=str(root_a), executable=str(exe_b))
    )
    assert ID.REASON_EXE_NOT_UNDER_RELEASES in res.reasons


# ── leg 5: manifest row ─────────────────────────────────────────────────
def test_leg5_manifest_row_missing(tmp_path):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, env_marker="ghost"))
    assert ID.REASON_MANIFEST_ROW_MISSING in res.reasons


def test_leg5_deployment_not_armed(tmp_path):
    res = ID.evaluate_arming_gate(
        **_valid(tmp_path, env_marker="demo", manifest=M.load_manifest())
    )
    assert ID.REASON_DEPLOYMENT_NOT_ARMED in res.reasons


def test_leg5_manifest_none(tmp_path):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, manifest=None))
    assert ID.REASON_MANIFEST_ROW_MISSING in res.reasons


# ── boot-smoke hardening ────────────────────────────────────────────────
@pytest.mark.parametrize("port", [None, 0, 32768, 40000, 60999])
def test_hardening_main_port_ephemeral(tmp_path, port):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, main_port=port))
    assert ID.REASON_MAIN_PORT_EPHEMERAL in res.reasons


@pytest.mark.parametrize("port", [9797, 1, 65535, 61000])
def test_hardening_main_port_ok(tmp_path, port):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, main_port=port))
    assert ID.REASON_MAIN_PORT_EPHEMERAL not in res.reasons


def test_hardening_exe_is_current_release_passes(tmp_path):
    # The legit promoted live shape: current -> releases/<ver> == exe.parent.
    res = ID.evaluate_arming_gate(**_valid(tmp_path))
    assert ID.REASON_EXE_NOT_CURRENT_RELEASE not in res.reasons
    assert res.armed is True


def test_hardening_staged_boot_smoke_refused(tmp_path):
    # A frozen release booted from a STAGED (NOT current) release dir: the exe
    # is under releases/<candidate> while current still -> the old release.
    # This dodge passes C1 (frozen + under releases) but must NOT arm.
    root = tmp_path / "install"
    old = root / "releases" / "v0.31.0"
    old.mkdir(parents=True)
    cand = root / "releases" / _VER
    cand.mkdir(parents=True)
    exe = cand / "ensemble-prod"
    exe.write_text("")
    os.symlink(old, root / "current")  # current -> OLD, exe under CANDIDATE
    res = ID.evaluate_arming_gate(
        **_valid(
            tmp_path / "other",
            install_dir=str(root.resolve()),
            executable=str(exe.resolve()),
        )
    )
    assert ID.REASON_EXE_NOT_CURRENT_RELEASE in res.reasons
    assert res.armed is False


# ── platform ────────────────────────────────────────────────────────────
def test_platform_unsupported(tmp_path):
    res = ID.evaluate_arming_gate(**_valid(tmp_path, platform="macos"))
    assert ID.REASON_PLATFORM_UNSUPPORTED in res.reasons
    assert res.armed is False


# ── reasons accumulate ──────────────────────────────────────────────────
def test_reasons_accumulate(tmp_path):
    res = ID.evaluate_arming_gate(
        **_valid(tmp_path, frozen=False, env_marker=None, env_source=None)
    )
    assert ID.REASON_NOT_FROZEN in res.reasons
    assert ID.REASON_ENV_UNRESOLVED in res.reasons
    assert len(res.reasons) >= 2


# ── pytest default-off ──────────────────────────────────────────────────
def test_resolve_arming_gate_pytest_default_off():
    res = ID.resolve_arming_gate(M.fenced_rig_manifest(), main_port=9797)
    assert res.armed is False
    assert res.reasons == (ID.REASON_PYTEST_DEFAULT_OFF,)


# ── M1: the current-release leg FAILS CLOSED on OSError ─────────────────
def test_hardening_current_unreadable_fails_closed(tmp_path, monkeypatch):
    """M1: an OSError while reading ``current`` must FAIL CLOSED — reason
    ``exe-not-current-release``, gate refuses (the pre-fix behaviour was a
    silent fail-open ``pass``, unlike every sibling leg)."""
    kw = _valid(tmp_path)  # build the install BEFORE the resolve patch
    real_resolve = Path.resolve

    def resolve_with_io_error(self, *args, **kwargs):
        if self.name == "current":
            raise OSError(5, "simulated unreadable current")
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve_with_io_error)
    res = ID.evaluate_arming_gate(**kw)
    assert res.armed is False
    assert ID.REASON_EXE_NOT_CURRENT_RELEASE in res.reasons


# ── M6: leg 5 classifies on the TYPED reason, not the message ───────────
def test_leg5_typed_reason_classifies_not_armed_even_without_prefix(tmp_path, monkeypatch):
    """M6: a ManifestError carrying reason=deployment-not-armed classifies as
    ``deployment-not-armed`` even when the message lacks the old prefix."""

    def _raise(manifest, env_name):
        raise M.ManifestError("totally different message", reason="deployment-not-armed")

    monkeypatch.setattr(ID.M, "resolve_armed_deployment", _raise)
    res = ID.evaluate_arming_gate(**_valid(tmp_path))
    assert ID.REASON_DEPLOYMENT_NOT_ARMED in res.reasons
    assert ID.REASON_MANIFEST_ROW_MISSING not in res.reasons


def test_leg5_message_prefix_alone_no_longer_classifies(tmp_path, monkeypatch):
    """M6 (inverted): the message-prefix path is gone — a ManifestError
    WITHOUT a typed reason maps to ``manifest-row-missing`` even when the
    message text carries the old ``deployment-not-armed`` prefix."""

    def _raise(manifest, env_name):
        raise M.ManifestError("deployment-not-armed: fake prefix message")

    monkeypatch.setattr(ID.M, "resolve_armed_deployment", _raise)
    res = ID.evaluate_arming_gate(**_valid(tmp_path))
    assert ID.REASON_MANIFEST_ROW_MISSING in res.reasons
    assert ID.REASON_DEPLOYMENT_NOT_ARMED not in res.reasons


# ── leg 5: NON-ManifestError resolver exception fails CLOSED ─────────────
def test_leg5_resolver_exception_fails_closed(tmp_path):
    """A resolver exception that is not a typed ManifestError (duck-typed /
    broken manifest) must never escape the gate: it fails CLOSED as
    ``manifest-row-missing`` (the row cannot be proven armed)."""

    class _BrokenManifest:
        armed_deployments = ()

        @property
        def deployments(self):
            raise ValueError("duck-typed manifest has no usable deployments")

    res = ID.evaluate_arming_gate(**_valid(tmp_path, manifest=_BrokenManifest()))
    assert res.armed is False
    assert ID.REASON_MANIFEST_ROW_MISSING in res.reasons
    assert ID.REASON_DEPLOYMENT_NOT_ARMED not in res.reasons


# ── leg 0: the operator kill switch (ENSEMBLE_SATELLITES_ENSURE) ─────────
@pytest.mark.parametrize("switch", ["0", "false", "NO", " off ", "Off"])
def test_kill_switch_false_tokens_short_circuit(tmp_path, switch):
    """A FALSE token short-circuits the gate: armed=False with EXACTLY the
    ``disabled-by-operator`` reason — no other leg reported, even though the
    baseline below would otherwise arm."""
    res = ID.evaluate_arming_gate(**_valid(tmp_path, ensure_switch=switch))
    assert res.armed is False
    assert res.reasons == (ID.REASON_DISABLED_BY_OPERATOR,)
    assert ID.REASON_DISABLED_BY_OPERATOR == "disabled-by-operator"
    assert res.detail == "skipped-gate: disabled-by-operator"


def test_kill_switch_short_circuits_before_every_other_leg(tmp_path):
    """Even with EVERY other leg failing, the switch alone is reported —
    proof the short-circuit returns before any other leg runs."""
    res = ID.evaluate_arming_gate(
        **_valid(
            tmp_path,
            frozen=False,
            env_marker=None,
            env_source=None,
            main_port=0,
            platform="macos",
            ensure_switch="0",
        )
    )
    assert res.reasons == (ID.REASON_DISABLED_BY_OPERATOR,)
    assert res.armed is False


@pytest.mark.parametrize("switch", ["1", "true", "yes", "on", "", "   ", None])
def test_kill_switch_non_false_values_leave_gate_unchanged(tmp_path, switch):
    """Any other value (incl. ``1``, empty, whitespace, absent) ⇒ unchanged."""
    res = ID.evaluate_arming_gate(**_valid(tmp_path, ensure_switch=switch))
    assert res.armed is True
    assert res.reasons == ()


def test_kill_switch_false_tokens_mirror_config():
    """The local frozen set mirrors ``daemon.config._PROACTIVE_FALSE_BOOLS``
    (imported HERE, never at gate time — the gate stays dependency-light)."""
    from daemon.config import _PROACTIVE_FALSE_BOOLS

    assert ID.FALSE_SWITCH_TOKENS == set(_PROACTIVE_FALSE_BOOLS)


def test_resolve_arming_gate_passes_the_switch_env(monkeypatch):
    """``resolve_arming_gate`` reads ``ENSEMBLE_SATELLITES_ENSURE`` and hands
    it to ``evaluate_arming_gate`` as ``ensure_switch``."""
    captured: dict = {}

    def fake_eval(**kwargs):
        captured.update(kwargs)
        return ID.GateResult(
            armed=False,
            reasons=(ID.REASON_DISABLED_BY_OPERATOR,),
            env_name=None,
            env_source=None,
            install_root=None,
            release_dir=None,
            release_version=None,
            detail="",
        )

    monkeypatch.setattr(ID, "_pytest_active", lambda: False)
    monkeypatch.setattr(ID, "evaluate_arming_gate", fake_eval)
    monkeypatch.setenv(ID.ENSURE_SWITCH_ENV, "off")
    res = ID.resolve_arming_gate(M.fenced_rig_manifest(), main_port=9797)
    assert ID.ENSURE_SWITCH_ENV == "ENSEMBLE_SATELLITES_ENSURE"
    assert captured["ensure_switch"] == "off"
    assert res.reasons == (ID.REASON_DISABLED_BY_OPERATOR,)
