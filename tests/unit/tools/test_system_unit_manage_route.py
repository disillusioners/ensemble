"""Pins the B3 system-unit manage route (2026-12-19 review cycle 1).

The promote/restart payload now runs as the DAEMON's uid (1000) in a
user-bus transient unit.  Controlling the SYSTEM daemon unit / watchdog
timers therefore needs ONE allowlisted authz route — ``sc_manage`` in
``scripts/upgrade/lib.sh`` (and its standalone twin ``_adopt_manage`` in
``adopt-unit.sh``, plus the Python twin ``_python_system_manage_argv``).
These are STRUCTURAL pins: they read the scripts and assert the manage
calls route through the helper (read-only probes stay direct).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LIB = ROOT / "scripts" / "upgrade" / "lib.sh"
STOP = ROOT / "scripts" / "stop-ensemble.sh"
ADOPT = ROOT / "scripts" / "upgrade" / "adopt-unit.sh"
PROMOTE = ROOT / "scripts" / "upgrade" / "promote.sh"
UJ = ROOT / "daemon" / "tools" / "upgrade_journal.py"


def _text(p: Path) -> str:
    return p.read_text()


# ── the bash helper ────────────────────────────────────────────────────────


def test_lib_defines_sc_manage_with_the_allowlist():
    s = _text(LIB)
    assert re.search(r"^sc_manage\(\)\s*\{", s, re.M), "sc_manage() not defined"
    m = re.search(r'^SC_MANAGE_VERBS="([^"]*)"', s, re.M)
    assert m, "SC_MANAGE_VERBS not defined"
    verbs = set(m.group(1).split())
    # The verbs the promote pipeline actually uses.
    assert {"stop", "start", "kill", "reset-failed"} <= verbs, verbs


def test_lib_uses_sudo_n_only_via_the_lane_marker():
    s = _text(LIB)
    # The helper must gate sudo on the explicit lane marker + non-root.
    assert "ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO" in s
    assert "sudo -n " in s
    # Never an interactive sudo inside the helper.
    assert "sudo -n " in s and "sudo \"${argv[@]}\"" not in s


def test_no_direct_system_manage_literals_remain_in_lib():
    """Every ``systemctl stop/start/kill/reset-failed`` manage call in lib.sh
    now routes through ``sc_manage`` (read-only show/is-active stay direct)."""
    s = _text(LIB)
    offenders = re.findall(
        r'"\$SYSTEMCTL_BIN"\s+(stop|start|kill|reset-failed|restart|enable|disable)\b',
        s,
    )
    # ``start``/``stop`` appear in MESSAGE strings (e.g. _warn "$SYSTEMCTL_BIN
    # start ...") — those are not invocations.  The regex above only matches
    # the quoted binary immediately followed by a verb, which IS an
    # invocation; assert none remain.
    assert offenders == [], offenders


def test_stop_script_routes_the_unit_stop_and_kill_through_sc_manage():
    s = _text(STOP)
    assert "sc_manage stop \"$SU_UNIT\"" in s
    assert "sc_manage kill \"$SU_UNIT\"" in s
    assert '"$SYSTEMCTL_BIN" stop "$SU_UNIT"' not in s
    assert '"$SYSTEMCTL_BIN" kill "$SU_UNIT"' not in s


def test_adopt_unit_has_its_standalone_twin_and_routes_through_it():
    s = _text(ADOPT)
    assert re.search(r"^_adopt_manage\(\)\s*\{", s, re.M)
    assert "_adopt_manage daemon-reload" in s
    assert "_adopt_manage enable --now \"$UNIT_NAME\"" in s
    assert '"$SYSTEMCTL_BIN" daemon-reload' not in s
    assert '"$SYSTEMCTL_BIN" enable --now' not in s


# ── keepdog-restore is LIVE and moved to the user bus ──────────────────────


def test_keepdog_restore_is_live_in_the_promote_flow():
    """Evidence it is a live consumer (not dead code): promote.sh calls the
    restore-transient arm as its P0.5 watchdog-hold step."""
    s = _text(PROMOTE)
    assert "_watchdog_rt_arm" in s


def test_keepdog_restore_mints_on_the_user_bus():
    s = _text(LIB)
    assert "sc_user_systemd_run" in s
    # The RT mint must no longer call systemd-run directly on the system bus.
    assert '"$SYSTEMD_RUN_BIN" \\\n        --on-active=' not in s
    # Its restore-time timer cancel is a USER-manager call.
    assert "sc_user_systemctl stop \"$rt_unit.timer\"" in s
    # The de-privileged RT carries the sudo marker for re-arming system timers.
    assert "--setenv=ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO=1" in s


# ── the Python twin ────────────────────────────────────────────────────────


def test_python_manage_twin_exists_and_spawn_marks_the_lane():
    s = _text(UJ)
    assert "def _python_system_manage_argv(" in s
    assert "ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO" in s
