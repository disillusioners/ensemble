"""Unit tests for the Empress_Love promote arm (Part 3) — the operator-set
flag basis on a live promote.

THE TRUTHFUL RECEIPT (plan R2): the WRITTEN ``PendingOp`` must carry
``confirmed_by_human is False``, ``nonce_consumed is False``, ``nonce is
None`` and ``authorization_basis == "empress_lovely_care"`` — the journal must
never claim a human confirmation or a nonce that never happened.

THE ATTESTATION CARRIER (council C1): the arm passes ``--operator-attested``
(the script's EXISTING honest lane) plus the SEPARATE, still-required
``ENSEMBLE_UPGRADE_LIVE=1``. It NEVER passes ``--f2-verified-closed`` — that
flag would stamp ``f2_verified_closed:true`` into the journal, i.e. assert
that the F2 user-origin forge lane is verified CLOSED (a fabrication).

COUNTER-MUTATION: dropping ``authorization_basis`` from the written op REDs
the receipt test; swapping ``--operator-attested`` for ``--f2-verified-closed``
in the extras helper REDs the carrier test; lifting the target rule REDs the
explicit-target refusal.
"""

from __future__ import annotations

import inspect
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

import daemon.tools.upgrade_db_preflight as udp
import daemon.tools.upgrade_tools as ut
from daemon.services import empress_lovely_care
from daemon.tools import upgrade_journal as uj
from daemon.tools.upgrade_tools import create_upgrade_tools

INSTANCE_ID = "inst-upgrade-empress-arm-1"


# ── fixtures ──────────────────────────────────────────────────────────────


def _write_manifest(install: Path, version: str, *, rollback_safe: bool = True) -> None:
    rel = install / "releases" / version
    rel.mkdir(parents=True, exist_ok=True)
    (rel / "manifest.json").write_text(
        json.dumps(
            {
                "version": version,
                "binary_version": f"v{version}",
                "staged_at": "2026-08-22T09:00:00Z",
                "rollback_safe": rollback_safe,
                "known_schema_gen": 14,
            }
        ),
        encoding="utf-8",
    )


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A FAKE staged install: current -> 1.2.2, staged 1.2.3 (+ 1.2.4)."""
    monkeypatch.delenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", raising=False)
    inst = tmp_path / "install"
    (inst / "releases").mkdir(parents=True)
    uj.journal_init(inst)
    uj.ensure_extensions(inst)
    _write_manifest(inst, "1.2.2")
    _write_manifest(inst, "1.2.3")
    _write_manifest(inst, "1.2.4")
    (inst / "current").symlink_to("releases/1.2.2")
    return inst


def _base_manager() -> MagicMock:
    mgr = MagicMock(name="InstanceManager")
    mgr.config.daemon.port = 0
    task_repo = MagicMock(name="task_repo")
    task_repo.has_instance_busy = MagicMock(return_value=False)
    mgr._task_repo = task_repo
    mgr._queue_repository = None
    mgr._user_origin_windows = {}
    mgr._inherited_provenance_windows = {}
    mgr._user_origin_last_stamp = {}
    markers: list[dict] = []
    mgr.set_pending_system_execution = MagicMock(
        side_effect=lambda iid, spec: markers.append(dict(spec))
    )
    mgr._markers = markers
    return mgr


async def _default_pass_verdict(*_args: Any, **_kwargs: Any) -> udp.DbPreflightVerdict:
    """The db-preflight DEFAULT-PASS stub (the live arm's backup-artifact
    check reads a registry row no fixture carries)."""
    row = udp.ArtifactRow(
        lane=udp.DB_PREFLIGHT_LANE,
        artifact="pg_dumpall-fixture-default-pass.pgdump.zst",
        bytes=1024,
        finished_at=datetime.now(timezone.utc),
        integrity_ok=True,
    )
    return udp.DbPreflightVerdict.validated(row)


@pytest.fixture
def live_harness(install: Path, monkeypatch: pytest.MonkeyPatch):
    """The FAKE live harness: a /tmp fixture install + a mock manager."""
    monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
    monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
    monkeypatch.setattr(udp, "evaluate_db_preflight", _default_pass_verdict)
    manager = _base_manager()
    tools = {t.name: t for t in create_upgrade_tools(manager, INSTANCE_ID, agent_id="ari")}
    return {
        "tools": tools,
        "manager": manager,
        "install": install,
        "monkeypatch": monkeypatch,
    }


def _arm_flag(monkeypatch: pytest.MonkeyPatch, source: str = "db") -> None:
    monkeypatch.setattr(
        empress_lovely_care,
        "cached_flag_state",
        lambda: empress_lovely_care.FlagState(True, source, "resolved"),
    )


def _refusal_reason(out: str) -> str | None:
    match = re.search(r"REFUSED — reason=([a-z0-9-]+)", out)
    return match.group(1) if match else None


async def _upgrade(harness, **kwargs) -> str:
    params = {"target_env": "live", "dry_run": False}
    params.update(kwargs)
    return await harness["tools"]["system_upgrade"].ainvoke(params)


# ── the flag gate ─────────────────────────────────────────────────────────


class TestFlagGate:
    async def test_the_flag_off_refuses_even_with_the_param(self, live_harness) -> None:
        live_harness["monkeypatch"].setattr(
            empress_lovely_care,
            "cached_flag_state",
            lambda: empress_lovely_care.FlagState(False, "default", "resolved"),
        )
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "empress-lovely-care-off"

    async def test_an_unreadable_flag_refuses(self, live_harness) -> None:
        live_harness["monkeypatch"].setattr(
            empress_lovely_care,
            "cached_flag_state",
            lambda: empress_lovely_care.FlagState(False, "unreadable", "RuntimeError"),
        )
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "empress-lovely-care-unreadable"

    async def test_the_flag_does_not_unlock_the_nonce_path(
        self, live_harness
    ) -> None:
        """The DEFAULT path is unchanged: an ARMED flag never satisfies the
        3-factor ceremony (the user-confirmation + nonce still decide)."""
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(live_harness)
        assert _refusal_reason(out) == "user-confirmation-missing"

    async def test_a_non_live_target_refuses_the_flag_basis(
        self, live_harness
    ) -> None:
        """No silent basis downgrade: the flag basis exists for the LIVE
        target only. (The env-self-match gate runs FIRST — a cross-env
        target never reaches the basis rule.)"""
        live_harness["monkeypatch"].setenv("ENSEMBLE_SELF_ENV", "demo")
        live_harness["monkeypatch"].setattr(
            ut, "_resolve_install_dir", lambda self_env: live_harness["install"]
        )
        out = await _upgrade(
            live_harness, authorize_by="empress_lovely_care", target_env="demo"
        )
        assert _refusal_reason(out) == "empress-lovely-care-live-only"

    async def test_a_cross_env_target_still_refuses_env_self_match(
        self, live_harness
    ) -> None:
        """The env-self-match gate keeps its precedence."""
        live_harness["monkeypatch"].setenv("ENSEMBLE_SELF_ENV", "demo")
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "env-self-match"


# ── the target rule ───────────────────────────────────────────────────────


class TestTargetRule:
    async def test_the_newest_staged_release_is_armed(self, live_harness) -> None:
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert "UPGRADE ARMED" in out, out
        assert "target=1.2.4" in out, out

    async def test_an_explicit_older_version_is_refused(self, live_harness) -> None:
        """C1-cond-3: an explicit version that is not the newest
        staged-not-current refuses — no autonomous downgrade."""
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(
            live_harness, authorize_by="empress_lovely_care", version="1.2.3"
        )
        assert _refusal_reason(out) == "empress-lovely-care-explicit-target-refused"

    async def test_an_explicit_newest_version_is_armed(self, live_harness) -> None:
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(
            live_harness, authorize_by="empress_lovely_care", version="1.2.4"
        )
        assert "UPGRADE ARMED" in out, out

    async def test_a_manifest_unsafe_target_is_refused(self, live_harness) -> None:
        _write_manifest(live_harness["install"], "1.2.4", rollback_safe=False)
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) in (
            "manifest-unsafe",
            "empress-lovely-care-target-not-staged",
        )

    async def test_a_non_staged_target_is_refused(self, live_harness) -> None:
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(
            live_harness, authorize_by="empress_lovely_care", version="9.9.9"
        )
        assert _refusal_reason(out) == "target-not-staged"


# ── the bounds ────────────────────────────────────────────────────────────


class TestBounds:
    async def test_the_second_arm_inside_6h_is_refused(self, live_harness) -> None:
        _arm_flag(live_harness["monkeypatch"])
        first = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert "UPGRADE ARMED" in first, first
        second = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(second) == "empress-lovely-care-budget-exhausted"

    async def test_a_seeded_window_event_refuses(self, live_harness) -> None:
        """The bound is JOURNAL-DURABLE — a seeded event (as if a previous
        arm had happened) refuses the next one."""
        install = live_harness["install"]
        data = uj.journal_read(install)
        data.setdefault("empress_love_window", {"events": []})
        data["empress_love_window"]["events"].append(
            {
                "ts": uj.now_iso(),
                "kind": "promote",
                "run_id": "r-seeded",
            }
        )
        uj.journal_write(install, data)
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "empress-lovely-care-budget-exhausted"

    async def test_a_restart_event_does_not_consume_the_promote_budget(
        self, live_harness
    ) -> None:
        """The two bounds are independent (the kind filter)."""
        install = live_harness["install"]
        data = uj.journal_read(install)
        data.setdefault("empress_love_window", {"events": []})
        data["empress_love_window"]["events"].append(
            {"ts": uj.now_iso(), "kind": "restart", "run_id": "r-restart"}
        )
        uj.journal_write(install, data)
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert "UPGRADE ARMED" in out, out

    async def test_the_window_is_pruned_to_the_24h_horizon(self, live_harness) -> None:
        install = live_harness["install"]
        data = uj.journal_read(install)
        data.setdefault("empress_love_window", {"events": []})
        old = uj.iso_plus(uj.now_iso(), -(48 * 3600))
        data["empress_love_window"]["events"].append(
            {"ts": old, "kind": "promote", "run_id": "r-old"}
        )
        uj.journal_write(install, data)
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert "UPGRADE ARMED" in out, out
        data = uj.journal_read(install)
        events = data["empress_love_window"]["events"]
        assert [e["run_id"] for e in events] != ["r-old"]


# ── the truthful receipt ──────────────────────────────────────────────────


class TestTruthfulReceipt:
    async def test_the_written_pending_op_is_truthful(self, live_harness) -> None:
        _arm_flag(live_harness["monkeypatch"], source="env")
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert "UPGRADE ARMED" in out, out
        data = uj.journal_read(live_harness["install"])
        op = data["pending_op"]
        assert op["kind"] == "promote"
        assert op["env"] == "live"
        assert op["confirmed_by_human"] is False
        assert op["nonce_consumed"] is False
        assert op["nonce"] is None
        assert op["authorization_basis"] == "empress_lovely_care"
        assert op["confirmed_source"] == "empress_lovely_care:env:operator-set"

    async def test_the_render_line_names_the_empress_authorization(
        self, live_harness
    ) -> None:
        _arm_flag(live_harness["monkeypatch"], source="db")
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert "confirmation: Empress_Lovely_Care authorization" in out, out
        assert "basis=empress_lovely_care" in out
        assert "source=db" in out
        assert "nonce=none" in out
        # NEVER the non-live wording on a live Empress arm.
        assert "none required (non-live target)" not in out

    async def test_the_journal_event_and_the_window_increment_land_once(
        self, live_harness
    ) -> None:
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(live_harness, authorize_by="empress_lovely_care")
        assert "UPGRADE ARMED" in out, out
        data = uj.journal_read(live_harness["install"])
        events = [
            h for h in data.get("history", []) if h.get("event") == "empress_lovely_care_arm"
        ]
        assert len(events) == 1
        assert "kind=promote" in events[0]["detail"]
        assert "basis=empress_lovely_care" in events[0]["detail"]
        window = data["empress_love_window"]["events"]
        assert len(window) == 1
        assert window[0]["kind"] == "promote"
        run_id = re.search(r"run_id=(r-\S+)", out).group(1)
        assert window[0]["run_id"] == run_id


# ── the dry run ───────────────────────────────────────────────────────────


class TestDryRun:
    async def test_the_dry_run_mints_no_nonce(self, live_harness) -> None:
        _arm_flag(live_harness["monkeypatch"])
        out = await _upgrade(
            live_harness, authorize_by="empress_lovely_care", dry_run=True
        )
        assert "CONFIRMATION REQUIRED" not in out, out
        assert "EMPRESS_LOVELY_CARE BASIS" in out, out
        data = uj.journal_read(live_harness["install"])
        assert not data.get("pending_actions"), data.get("pending_actions")

    async def test_the_dry_run_refuses_when_the_flag_is_off(self, live_harness) -> None:
        live_harness["monkeypatch"].setattr(
            empress_lovely_care,
            "cached_flag_state",
            lambda: empress_lovely_care.FlagState(False, "default", "resolved"),
        )
        out = await _upgrade(
            live_harness, authorize_by="empress_lovely_care", dry_run=True
        )
        assert "would REFUSE" in out, out
        assert "empress-lovely-care-off" in out, out


# ── the attestation carrier ───────────────────────────────────────────────


class TestAttestationCarrier:
    def _empress_op(self) -> uj.PendingOp:
        return uj.PendingOp(
            run_id="r-empress-1",
            kind="promote",
            env="live",
            authorization_basis="empress_lovely_care",
            confirmed_source="empress_lovely_care:db:operator-set",
        )

    def test_the_extras_are_exactly_the_attested_carrier(self) -> None:
        argv_ext, env_ext = uj._attested_arm_extras(self._empress_op())
        assert argv_ext == ["--operator-attested"]
        assert env_ext == {"ENSEMBLE_UPGRADE_LIVE": "1"}

    def test_a_non_empress_op_gets_nothing(self) -> None:
        assert uj._attested_arm_extras(None) == ([], {})
        plain = uj.PendingOp(run_id="r-1", kind="promote", env="live")
        assert uj._attested_arm_extras(plain) == ([], {})

    def test_the_f2_flag_appears_nowhere_in_the_empress_path(self) -> None:
        """``--f2-verified-closed`` must not appear in the Empress path — it
        would stamp ``f2_verified_closed:true`` (a fabrication)."""
        assert "--f2-verified-closed" not in inspect.getsource(
            uj._attested_arm_extras
        )
        assert "F2_VERIFIED_NOTE" not in inspect.getsource(uj._attested_arm_extras)
        assert "--f2-verified-closed" not in inspect.getsource(ut)
        argv_ext, env_ext = uj._attested_arm_extras(self._empress_op())
        assert "--f2-verified-closed" not in argv_ext
        assert "F2_VERIFIED_NOTE" not in env_ext

    def test_the_frozen_verified_helpers_are_untouched(self) -> None:
        """``is_verified_arm`` / ``_verified_arm_extras`` stay byte-identical
        and name-frozen — their pins are green."""
        assert uj.is_verified_arm.__name__ == "is_verified_arm"
        assert uj._verified_arm_extras.__name__ == "_verified_arm_extras"
        source = inspect.getsource(uj)
        assert "def is_verified_arm(op: PendingOp | None) -> bool:" in source
        assert (
            "def _verified_arm_extras(op: PendingOp | None) -> "
            "tuple[list[str], dict[str, str]]:" in source
        )
        # The frozen helper cannot serve the Empress basis.
        op = self._empress_op()
        assert uj.is_verified_arm(op) is False
        assert uj._verified_arm_extras(op) == ([], {})

    def test_the_live_confirm_var_is_not_ambient_allowlisted(self) -> None:
        assert "ENSEMBLE_UPGRADE_LIVE" not in uj.EXECUTOR_ENV_ALLOWLIST
        assert "ENSEMBLE_UPGRADE_LIVE" not in uj.EXECUTOR_ENV_PREFIXES


# ── the is_empress_arm truth table ────────────────────────────────────────


class TestIsEmpressArmTruthTable:
    def _op(self, **overrides: Any) -> uj.PendingOp:
        base = {
            "run_id": "r-1",
            "kind": "promote",
            "env": "live",
            "authorization_basis": "empress_lovely_care",
            "confirmed_source": "empress_lovely_care:db:operator-set",
        }
        base.update(overrides)
        return uj.PendingOp(**base)

    def test_the_truth_table(self) -> None:
        assert uj.is_empress_arm(self._op()) is True
        assert uj.is_empress_arm(None) is False
        assert uj.is_empress_arm(self._op(kind="restart")) is False
        assert uj.is_empress_arm(self._op(env="demo")) is False
        assert uj.is_empress_arm(self._op(env="dev")) is False
        assert uj.is_empress_arm(self._op(env="sandbox")) is False
        assert uj.is_empress_arm(self._op(authorization_basis="nonce")) is False
        assert uj.is_empress_arm(self._op(confirmed_source=None)) is False
        assert uj.is_empress_arm(self._op(confirmed_source="")) is False
        # A source that does not carry the empress prefix is NOT an empress arm.
        assert uj.is_empress_arm(self._op(confirmed_source="api:m-1")) is False

    def test_the_lies_do_not_change_the_verdict(self) -> None:
        """The predicate reads the BASIS, not the human/nonce bits."""
        assert uj.is_empress_arm(self._op(confirmed_by_human=True)) is True
        assert uj.is_empress_arm(self._op(nonce_consumed=True)) is True


# ── the executor sibling branch ───────────────────────────────────────────


class TestExecutorSiblingBranch:
    async def test_the_drain_forwards_the_attested_carrier(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The drain's SIBLING branch adds the flag to the argv and the
        live factor to the EXTRA env (never ambient)."""
        from daemon.manager import InstanceManager

        mgr = MagicMock(name="InstanceManager")
        mgr._pending_system_executions = {}
        mgr.set_pending_system_execution = lambda iid, spec: (
            mgr._pending_system_executions.update({iid: dict(spec)})
        )
        scripts = install / "scripts" / "upgrade"
        scripts.mkdir(parents=True)
        (scripts / "promote.sh").write_text("#!/bin/bash\ntrue\n", encoding="utf-8")
        uj.ensure_extensions(install)

        calls: list[dict] = []

        def _rec(argv, install_dir, extra_env=None, *, run_id=None,
                 unit_prefix="ensemble-upgrade-", unit_properties=None,
                 identity_stamper=None):
            calls.append(
                {
                    "argv": list(argv),
                    "extra_env": dict(extra_env or {}),
                    "unit_prefix": unit_prefix,
                }
            )
            return 424242, "(daemonized)"

        monkeypatch.setattr(uj, "spawn_executor", _rec)
        run_id = "r-drain-empress"
        uj.lock_acquire(install, run_id)
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id,
                kind="promote",
                env="live",
                target="1.2.3",
                authorization_basis="empress_lovely_care",
                confirmed_source="empress_lovely_care:db:operator-set",
            ),
        )
        mgr.set_pending_system_execution(
            INSTANCE_ID,
            {
                "kind": "promote",
                "env": "live",
                "run_id": run_id,
                "target": "1.2.3",
                "install_dir": str(install),
                "scripts_dir": str(scripts),
                "port": 0,
            },
        )
        result = await InstanceManager.drain_pending_system_execution(
            mgr, INSTANCE_ID
        )
        assert result is True
        argv = calls[0]["argv"]
        extra_env = calls[0]["extra_env"]
        assert "--operator-attested" in argv, argv
        assert "--f2-verified-closed" not in argv, argv
        assert extra_env.get("ENSEMBLE_UPGRADE_LIVE") == "1"
        assert "F2_VERIFIED_NOTE" not in extra_env
        uj.clear_pending_op(install)
        uj.lock_release(install, owner_pid=__import__("os").getpid())
