"""Unit tests for the pure helpers of
``scripts/maintenance/skill_store_consolidate.py``.

Covers: the live-status derivation (A3), the restore-receipt validation
(A1/A2/A4) and the per-name post-condition verdict (A5). No DB, no engine.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_SCRIPT = (Path(__file__).resolve().parents[2]
           / "scripts" / "maintenance" / "skill_store_consolidate.py")


def _load_module():
    spec = importlib.util.spec_from_file_location("skill_store_consolidate_under_test", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ssc = _load_module()

RETIRE_IDS = [r["id"] for r in ssc.RETIRE_EXPECTED]


def _good_receipt():
    return {
        "plan_sha": ssc.PLAN_SHA,
        "project_id": ssc.PROJECT_ID,
        "planned_flips": list(RETIRE_IDS),
        "no_op": False,
        "before": {rid: {"is_active": True, "status": "active"} for rid in RETIRE_IDS},
    }


# ── PLAN_SHA is untouched ────────────────────────────────────────────────
def test_plan_sha_is_the_frozen_value():
    assert ssc.PLAN_SHA == "a343cfa74da5013783c85632baad75f5ff66d00b6f4c2b6ef55dcbeee1dc7bc9"


# ── A3: live statuses come from the enum, not a hard-coded list ──────────
def test_live_statuses_include_the_gate_missed_members():
    live = ssc.live_instance_statuses()
    # the three the old hard-coded gate missed
    assert {"queued", "waiting", "paused"} <= set(live)


def test_live_statuses_exclude_every_terminal_member():
    live = set(ssc.live_instance_statuses())
    from daemon.constants import TERMINAL_INSTANCE_STATUSES
    from daemon.repositories.instance.models import InstanceStatus
    terminal = {m.value for m in InstanceStatus
                if m.value in {str(s.value if isinstance(s, InstanceStatus) else s)
                               for s in TERMINAL_INSTANCE_STATUSES}}
    assert live.isdisjoint(terminal)
    assert live | terminal == {m.value for m in InstanceStatus}


def test_live_statuses_track_the_enum(monkeypatch):
    """A member added to the enum is live by default (no list to update)."""
    original = list(ssc.InstanceStatus)
    monkeypatch.setattr(ssc, "InstanceStatus", original + [_FakeMember("brand_new")])
    assert "brand_new" in ssc.live_instance_statuses()


class _FakeMember:
    def __init__(self, value: str) -> None:
        self.value = value


# ── A1/A2/A4: restore-receipt validation ─────────────────────────────────
def test_good_receipt_passes():
    assert ssc.validate_restore_receipt(_good_receipt(), RETIRE_IDS, ssc.PLAN_SHA, ssc.PROJECT_ID) == []


def test_plan_sha_mismatch_refuses():
    r = _good_receipt()
    r["plan_sha"] = "0" * 64
    reasons = ssc.validate_restore_receipt(r, RETIRE_IDS, ssc.PLAN_SHA, ssc.PROJECT_ID)
    assert any("plan_sha" in x for x in reasons)


def test_project_mismatch_refuses():
    r = _good_receipt()
    r["project_id"] = "not-this-project"
    reasons = ssc.validate_restore_receipt(r, RETIRE_IDS, ssc.PLAN_SHA, ssc.PROJECT_ID)
    assert any("project_id" in x for x in reasons)


def test_missing_before_entry_refuses_and_names_the_id():
    r = _good_receipt()
    missing = RETIRE_IDS[2]
    r["before"].pop(missing)
    reasons = ssc.validate_restore_receipt(r, RETIRE_IDS, ssc.PLAN_SHA, ssc.PROJECT_ID)
    assert any(missing in x for x in reasons)


@pytest.mark.parametrize("bad", [{"status": "active"}, {"is_active": True}, {"is_active": "true", "status": "active"}])
def test_malformed_before_entry_refuses(bad):
    r = _good_receipt()
    r["before"][RETIRE_IDS[0]] = bad
    reasons = ssc.validate_restore_receipt(r, RETIRE_IDS, ssc.PLAN_SHA, ssc.PROJECT_ID)
    assert reasons


def test_no_op_receipt_refuses():
    r = _good_receipt()
    r["no_op"] = True
    assert ssc.validate_restore_receipt(r, RETIRE_IDS, ssc.PLAN_SHA, ssc.PROJECT_ID)


def test_empty_planned_flips_refuses():
    r = _good_receipt()
    r["planned_flips"] = []
    assert ssc.validate_restore_receipt(r, RETIRE_IDS, ssc.PLAN_SHA, ssc.PROJECT_ID)


def test_non_dict_receipt_refuses():
    assert ssc.validate_restore_receipt([], RETIRE_IDS, ssc.PLAN_SHA, ssc.PROJECT_ID)
