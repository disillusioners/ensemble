"""Unit tests for ``system_restart`` under the Empress_Love flag (Part 3c).

The DEFAULT path (``authorize_by="provenance"``) is BYTE-IDENTICAL: the
provenance verdict still decides, and a ``no-user-provenance`` autonomous
call with the default param is still refused. The flag basis is LIVE-only
and REPLACES the provenance verdict (council C5) — it never supplements it.

The live rails are UNCHANGED, and the GLOBAL restart budget (<=3/24h) stays
the OUTER brake: it is evaluated BEFORE the Empress sub-cap, so an exhausted
global budget refuses first.

COUNTER-MUTATION: making the Empress branch supplement (not replace) the
provenance verdict REDs the default-path case; lifting the live-only rule
REDs the non-live case; removing the global-rail precedence REDs the
ordering case.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import daemon.tools.upgrade_tools as ut
from daemon.services import empress_lovely_care
from daemon.tools import upgrade_journal as uj
from daemon.tools.upgrade_tools import create_upgrade_tools

INSTANCE_ID = "inst-restart-empress-1"


# ── fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture
def install(tmp_path: Path) -> Path:
    inst = tmp_path / "install"
    (inst / "releases").mkdir(parents=True)
    uj.journal_init(inst)
    uj.ensure_extensions(inst)
    return inst


def _manager() -> MagicMock:
    mgr = MagicMock(name="InstanceManager")
    mgr.config.daemon.port = 0
    task_repo = MagicMock()
    task_repo.has_instance_busy = MagicMock(return_value=False)
    mgr._task_repo = task_repo
    mgr._user_origin_windows = {}
    mgr._inherited_provenance_windows = {}
    mgr._user_origin_last_stamp = {}
    markers: list[dict] = []
    mgr.set_pending_system_execution = MagicMock(
        side_effect=lambda iid, spec: markers.append(dict(spec))
    )
    mgr._markers = markers
    return mgr


def _boot_epoch_aged(seconds: int = 1200) -> None:
    from daemon.services.boot_epoch import set_boot_epoch

    set_boot_epoch(
        (datetime.now(timezone.utc) - timedelta(seconds=seconds)).replace(
            tzinfo=None
        )
    )


@pytest.fixture
def live_harness(install: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
    monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
    monkeypatch.delenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", raising=False)
    _boot_epoch_aged()
    manager = _manager()
    tools = {t.name: t for t in create_upgrade_tools(manager, INSTANCE_ID, agent_id="ari")}
    return {"tools": tools, "manager": manager, "install": install, "monkeypatch": monkeypatch}


def _arm(monkeypatch: pytest.MonkeyPatch, source: str = "db") -> None:
    monkeypatch.setattr(
        empress_lovely_care,
        "cached_flag_state",
        lambda: empress_lovely_care.FlagState(True, source, "resolved"),
    )


def _refusal_reason(out: str) -> str | None:
    match = re.search(r"REFUSED — reason=([a-z0-9-]+)", out)
    return match.group(1) if match else None


async def _restart(harness, **kwargs) -> str:
    params = {
        "target_env": "live",
        "reason": "activate the stage tree repo path",
        "dry_run": False,
    }
    params.update(kwargs)
    return await harness["tools"]["system_restart"].ainvoke(params)


# ── the default path is unchanged ─────────────────────────────────────────


class TestDefaultPathUnchanged:
    async def test_the_default_path_still_refuses_without_provenance(
        self, live_harness
    ) -> None:
        """The DEFAULT param keeps the provenance gate: an autonomous call
        with no user-origin window is still refused."""
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness)
        assert _refusal_reason(out) == "no-user-provenance"

    async def test_the_default_path_still_arms_with_provenance(
        self, live_harness
    ) -> None:
        """The default path is byte-identical: a genuine user-origin window
        arms the restart exactly as before."""
        live_harness["manager"]._user_origin_windows[INSTANCE_ID] = {
            "source": "api",
            "message_id": "m-1",
            "stamped_at": uj.now_iso(),
            "expires_at": uj.iso_plus(uj.now_iso(), uj.USER_ORIGIN_WINDOW_S),
        }
        out = await _restart(live_harness)
        assert "RESTART SCHEDULED" in out, out
        data = uj.journal_read(live_harness["install"])
        op = data["pending_op"]
        assert op["authorization_basis"] == "provenance"
        assert op["confirmed_by_human"] is False
        assert op["confirmed_source"] is None


# ── the live-only basis rule ──────────────────────────────────────────────


class TestLiveOnlyBasis:
    async def test_a_non_live_target_refuses_the_flag_basis(
        self, live_harness
    ) -> None:
        """No silent basis downgrade: the flag basis is LIVE-only."""
        live_harness["monkeypatch"].setenv("ENSEMBLE_SELF_ENV", "demo")
        _arm(live_harness["monkeypatch"])
        out = await _restart(
            live_harness, target_env="demo", authorize_by="empress_lovely_care"
        )
        assert _refusal_reason(out) == "empress-lovely-care-live-only"

    async def test_an_invalid_basis_is_refused_by_the_schema(
        self, live_harness
    ) -> None:
        """The Literal schema is the FIRST gate: an unknown basis never
        reaches the tool body (the in-body ``invalid-authorize-by`` check
        stays as the defense in depth for a caller that bypasses the
        schema)."""
        with pytest.raises(Exception):
            await _restart(live_harness, authorize_by="nonsense")

    def test_the_schema_enum_is_exactly_the_two_bases(self, live_harness) -> None:
        tool = live_harness["tools"]["system_restart"]
        schema = tool.args_schema.model_json_schema()
        prop = schema["properties"]["authorize_by"]
        values = prop.get("enum")
        if values is None:
            values = [
                entry["const"]
                for entry in prop.get("anyOf", [])
                if "const" in entry
            ]
        assert set(values) == {"provenance", "empress_lovely_care"}
        assert prop.get("default") == "provenance"


# ── the flag gate ─────────────────────────────────────────────────────────


class TestFlagGate:
    async def test_the_flag_off_refuses(self, live_harness) -> None:
        live_harness["monkeypatch"].setattr(
            empress_lovely_care,
            "cached_flag_state",
            lambda: empress_lovely_care.FlagState(False, "default", "resolved"),
        )
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "empress-lovely-care-off"

    async def test_an_unreadable_flag_refuses(self, live_harness) -> None:
        live_harness["monkeypatch"].setattr(
            empress_lovely_care,
            "cached_flag_state",
            lambda: empress_lovely_care.FlagState(False, "unreadable", "RuntimeError"),
        )
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "empress-lovely-care-unreadable"

    async def test_the_flag_replaces_the_provenance_verdict(
        self, live_harness
    ) -> None:
        """On the flag basis the provenance gate does NOT apply: an
        autonomous call (no user-origin window) arms."""
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert "RESTART SCHEDULED" in out, out
        assert "no-user-provenance" not in out


# ── the rails ─────────────────────────────────────────────────────────────


class TestRails:
    async def test_the_reason_is_still_required(self, live_harness) -> None:
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, reason="ab", authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "reason-required"

    async def test_the_global_rail_refuses_before_the_empress_subcap(
        self, live_harness
    ) -> None:
        """The GLOBAL budget (<=3/24h) is the OUTER brake — it is
        evaluated first, so an exhausted global budget refuses before the
        Empress sub-cap."""
        install = live_harness["install"]
        data = uj.journal_read(install)
        window = data.get("restart_window") or {"events": []}
        for _ in range(3):
            window["events"].append(uj.now_iso())
        data["restart_window"] = window
        uj.journal_write(install, data)
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "restart-budget-exceeded"

    async def test_the_empress_subcap_refuses_at_the_second_arm_in_6h(
        self, live_harness
    ) -> None:
        """<=1 per 6h: the second Empress-basis restart inside the window
        refuses."""
        install = live_harness["install"]
        data = uj.journal_read(install)
        data.setdefault("empress_love_window", {"events": []})
        data["empress_love_window"]["events"].append(
            {"ts": uj.now_iso(), "kind": "restart", "run_id": "r-seeded"}
        )
        uj.journal_write(install, data)
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "empress-lovely-care-restart-budget-exhausted"

    async def test_the_empress_subcap_refuses_at_the_third_arm_in_24h(
        self, live_harness
    ) -> None:
        """<=2 per 24h: two older-but-inside-24h events refuse the third."""
        install = live_harness["install"]
        data = uj.journal_read(install)
        data.setdefault("empress_love_window", {"events": []})
        for index in range(2):
            data["empress_love_window"]["events"].append(
                {
                    "ts": uj.iso_plus(uj.now_iso(), -(7 * 3600)),
                    "kind": "restart",
                    "run_id": f"r-old-{index}",
                }
            )
        uj.journal_write(install, data)
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert _refusal_reason(out) == "empress-lovely-care-restart-budget-exhausted"

    async def test_a_promote_event_does_not_consume_the_restart_budget(
        self, live_harness
    ) -> None:
        """The two bounds are independent (the kind filter)."""
        install = live_harness["install"]
        data = uj.journal_read(install)
        data.setdefault("empress_love_window", {"events": []})
        data["empress_love_window"]["events"].append(
            {"ts": uj.now_iso(), "kind": "promote", "run_id": "r-promote"}
        )
        uj.journal_write(install, data)
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert "RESTART SCHEDULED" in out, out


# ── the receipt ───────────────────────────────────────────────────────────


class TestReceipt:
    async def test_the_pending_op_carries_the_basis(self, live_harness) -> None:
        _arm(live_harness["monkeypatch"], source="env")
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert "RESTART SCHEDULED" in out, out
        data = uj.journal_read(live_harness["install"])
        op = data["pending_op"]
        assert op["kind"] == "restart"
        assert op["env"] == "live"
        assert op["authorization_basis"] == "empress_lovely_care"
        assert op["confirmed_source"] == "empress_lovely_care:env:operator-set"
        assert op["confirmed_by_human"] is False
        assert op["nonce"] is None

    async def test_the_audit_row_carries_the_basis(self, live_harness) -> None:
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert "RESTART SCHEDULED" in out, out
        data = uj.journal_read(live_harness["install"])
        run_id = re.search(r"run_id=(r-\S+)", out).group(1)
        row = data["restart_audits"][run_id]
        assert row["authorization_basis"] == "empress_lovely_care"
        assert row["confirmed_source"] == "empress_lovely_care:db:operator-set"
        assert row["outcome"] == "pending"

    async def test_the_journal_events_are_written(self, live_harness) -> None:
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert "RESTART SCHEDULED" in out, out
        data = uj.journal_read(live_harness["install"])
        events = [
            h for h in data.get("history", []) if h.get("event") == "empress_lovely_care_restart"
        ]
        assert len(events) == 1
        assert "basis=empress_lovely_care" in events[0]["detail"]
        window = data["empress_love_window"]["events"]
        assert len(window) == 1
        assert window[0]["kind"] == "restart"

    async def test_the_pending_wake_is_armed(self, live_harness) -> None:
        """The PendingWake leg is RETAINED on the flag basis (C5-cond-4) —
        it MUST be test-pinned, not assumed."""
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert "RESTART SCHEDULED" in out, out
        data = uj.journal_read(live_harness["install"])
        wakes = data.get("pending_wakes") or {}
        assert wakes, data.get("pending_wakes")
        run_id = re.search(r"run_id=(r-\S+)", out).group(1)
        assert run_id in wakes
        assert wakes[run_id]["kind"] == "restart"

    async def test_the_execution_marker_carries_the_gate_passed_flag(
        self, live_harness
    ) -> None:
        """The marker means "the LIVE authorization gate PASSED" — the drain
        mints ENSEMBLE_RESTART_LIVE=1 iff it is present (absent =>
        restart.sh's live guard exits 78)."""
        _arm(live_harness["monkeypatch"])
        out = await _restart(live_harness, authorize_by="empress_lovely_care")
        assert "RESTART SCHEDULED" in out, out
        markers = live_harness["manager"]._markers
        assert markers, "no execution marker was set"
        assert markers[0].get("provenance_ok") is True
        assert markers[0].get("authorization_basis") == "empress_lovely_care"


# ── the dry run ───────────────────────────────────────────────────────────


class TestDryRun:
    async def test_the_dry_run_changes_nothing(self, live_harness) -> None:
        install = live_harness["install"]
        before = (install / "releases" / "state.json").read_bytes()
        _arm(live_harness["monkeypatch"])
        out = await _restart(
            live_harness, authorize_by="empress_lovely_care", dry_run=True
        )
        assert "RESTART VERDICT" in out, out
        assert "Empress_Lovely_Care flag" in out, out
        assert (install / "releases" / "state.json").read_bytes() == before

    async def test_the_dry_run_renders_the_flag_refusal(self, live_harness) -> None:
        live_harness["monkeypatch"].setattr(
            empress_lovely_care,
            "cached_flag_state",
            lambda: empress_lovely_care.FlagState(False, "default", "resolved"),
        )
        out = await _restart(
            live_harness, authorize_by="empress_lovely_care", dry_run=True
        )
        assert "REFUSE reason=empress-lovely-care-off" in out, out
        assert "would_arm: NO" in out, out
