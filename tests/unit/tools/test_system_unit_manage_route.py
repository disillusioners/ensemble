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
    # C2-W2: the EXACT set — every verb has an actual in-tree call site
    # (stop/kill: stop-ensemble.sh + the watchdog hold + the hand-back
    # repair; start: the repair / scope-arm / watchdog restore; reset-failed:
    # the hand-back hygiene step).  A SUPERSET is a failure: speculative
    # breadth is exactly what C2-W2 removed (restart/enable/disable/
    # daemon-reload had ZERO sc_manage call sites).
    assert verbs == {"stop", "start", "kill", "reset-failed"}, verbs


def test_lib_pins_the_exact_unit_family_and_no_scope():
    s = _text(LIB)
    # The family tuple is pinned EXACTLY: ensemble-*.service + ensemble-*.timer
    # (the daemon/restart units and the watchdog timers).  ``*.scope`` has no
    # in-tree call site and must NOT be allowlisted.
    assert "ensemble-*.service|ensemble-*.timer) ;;" in s
    assert "ensemble-*.scope" not in s, "a *.scope unit is still allowlisted"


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


def test_every_bounded_manage_site_uses_the_exec_twin():
    """C2-W4 — a `sc_manage` (function) under `_run_bounded` makes `$!` the
    WRAPPER SUBSHELL, so the budget kill never reaches the real client.  Every
    bounded site must therefore ride `sc_manage_exec` (validates, then execs)."""
    for path in (LIB, STOP):
        s = _text(path)
        offenders = re.findall(r"_run_bounded [^\n]*-- sc_manage ", s)
        assert offenders == [], (str(path), offenders)
        assert "sc_manage_exec" in s, path
    lib = _text(LIB)
    assert re.search(r"^sc_manage_exec\(\)\s*\{", lib, re.M), "sc_manage_exec() not defined"
    assert "exec sudo -n \"${SC_MANAGE_ARGV[@]}\"" in lib
    assert "exec \"${SC_MANAGE_ARGV[@]}\"" in lib


def test_stop_script_routes_the_unit_stop_and_kill_through_sc_manage():
    s = _text(STOP)
    # The BOUNDED stop rides the exec twin (C2-W4: the budget kill must reach
    # the real client, not a wrapper subshell); the unbounded SIGKILL
    # escalation keeps the plain form (its refusal is surfaced since the
    # cycle-2 fold-in).
    assert "_run_bounded \"$STOP_SCRIPT_BUDGET_S\" -- sc_manage_exec stop \"$SU_UNIT\"" in s
    assert "sc_manage kill \"$SU_UNIT\"" in s
    assert "sc_manage kill \"$SU_UNIT\" 2>/dev/null || true" not in s, (
        "the kill escalation discards the refusal text again"
    )
    assert '"$SYSTEMCTL_BIN" stop "$SU_UNIT"' not in s
    assert '"$SYSTEMCTL_BIN" kill "$SU_UNIT"' not in s


def test_adopt_unit_routes_its_manage_calls_through_the_adopt_twin():
    s = _text(ADOPT)
    assert re.search(r"^_adopt_manage\(\)\s*\{", s, re.M)
    assert "_adopt_manage daemon-reload" in s
    assert "_adopt_manage enable --now \"$UNIT_NAME\"" in s
    # No DIRECT invocation survives — every systemctl call goes through the
    # twin (the argv the twin BUILDS may of course name $SYSTEMCTL_BIN).
    assert re.search(
        r'^\s*"\$SYSTEMCTL_BIN"\s+(daemon-reload|enable)', s, re.M
    ) is None, "a direct systemctl invocation is back in adopt-unit.sh"


def test_adopt_twin_keeps_only_its_called_verbs_and_the_one_option():
    """C2-W2 (adopt half): its own allowlist is EXACT — daemon-reload and
    enable, both with real call sites; and ``--now`` is the ONE option, only
    in this twin (lib.sh's sc_manage accepts no options at all)."""
    s = _text(ADOPT)
    assert "daemon-reload|enable) ;;" in s
    assert "--now) continue ;;" in s
    # C2-W3's guard is the SHARED lib.sh helper (adopt sources lib.sh) —
    # the twin must call it, never re-implement a private copy.
    assert "_sc_is_host_systemctl" in s
    assert "_adopt_is_host_systemctl" not in s, (
        "the authorization proof is duplicated again"
    )
    assert '[ "$SYSTEMCTL_BIN" = "systemctl" ]' not in s, (
        "the bare-name trust is back — sudo must key off the RESOLVED path"
    )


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
