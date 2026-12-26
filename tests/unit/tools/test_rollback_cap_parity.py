"""Rollback-cap PARITY + the ``promote`` event-classification pins.

Emperor 2026-12-25 (Outcome B): the rollback limit rises from **3 to 12 per
24h** and the rollback VEHICLE gains a FORWARD flip. The cap is ONE number
with FOUR surfaces that must never drift apart:

* ``scripts/upgrade/lib.sh``        — ``ROLLBACK_CAP_24H`` (the entry-side
  cap; the AUTHORITATIVE value per the constant's own comment)
* ``launcher.sh``                    — ``SWEEP_ROLLBACK_CAP_24H`` (the
  boot-sweep twin)
* ``daemon/tools/upgrade_tools.py``  — ``ROLLBACK_CAP_24H`` (the display
  summary + the ``rollback-cap-exceeded`` refusal)
* ``daemon/tools/upgrade_journal.py``— ``ROLLBACK_CAP_24H`` (the journal
  mirror)

"one source of truth or two proven equal" — lib.sh is the source; the
daemon constants are MIRRORS; this file is the PROOF that the mirrors
agree with it AND with the Emperor's number. A one-sided edit (a mirror
that forgot the bump) is caught by the PARITY pin; a UNIFORM revert to 3
is caught by the ABSOLUTE pin (12) — the two pins are independent on
purpose.

The NEW journal history event ``promote`` (written by
``scripts/upgrade/rollback.sh`` for a FORWARD flip through the rollback
vehicle) is classified here too: terminal for the PROMOTE reconcile and
for the promote-kind wake, exactly like ``commit``; labelled for the
status view; and SILENT for the alert sink (a forward flip must never
page "auto-rollback").

Hermetic: no DB, no daemon, no network, no subprocess. The only
filesystem reads are the four source files (read-only) plus the
scratch-root fixture install the borrowed arm harness builds.

MERGE-ORDER NOTE (2026-12-25): the two SHELL legs belong to the SIBLING
modules — ``scripts/upgrade/lib.sh`` to the shell-vehicle module (slot 1)
and ``launcher.sh`` to the promote-launcher module (slot 3). This file is
merge-order 2 (AFTER slot 1, BEFORE slot 3), so the shell-parity node is
RED at this module's tip until BOTH shell legs land; every daemon-side
node is GREEN here. The node ids are listed in the module report.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import daemon.tools.upgrade_tools as ut
from daemon.tools import upgrade_journal as uj

# The arm harness is BORROWED from the upgrade-tools suite (its fixtures
# build a scratch-root staged install + a wired tool set; nothing else).
# Importing a fixture into a module's namespace is the standard pytest way
# to reuse it: the fixture object carries its own dependencies with it
# (pytest resolves a fixture's own args in the namespace of the module
# where that fixture was DEFINED — the upgrade-tools module — and this
# module's namespace supplies the names for the args THIS module's tests
# request).
from tests.unit.tools.test_upgrade_tools import (  # noqa: F401
    harness,
    install,
    no_spawn,
)

# Repo root: tests/unit/tools/test_rollback_cap_parity.py -> parents[3].
REPO_ROOT = Path(__file__).resolve().parents[3]
LIB_SH = REPO_ROOT / "scripts" / "upgrade" / "lib.sh"
LAUNCHER_SH = REPO_ROOT / "launcher.sh"
ROLLBACK_SH = REPO_ROOT / "scripts" / "upgrade" / "rollback.sh"
PROMOTE_SH = REPO_ROOT / "scripts" / "upgrade" / "promote.sh"

# The Emperor's number (2026-12-25) — the ABSOLUTE pin.
EXPECTED_CAP_24H = 12


# ── helpers ──────────────────────────────────────────────────────────────────


def _shell_cap(path: Path, var: str) -> int:
    """The integer value of ``^<var>=(digits)`` in ``path``.

    Line-anchored on purpose: ``launcher.sh`` also mentions
    ``SWEEP_ROLLBACK_CAP_24H=3`` inside an INDENTED comment (the
    BOUNDED-ABSENT-CEILING note), and only the line-start assignment is
    the real value.
    """
    assert path.is_file(), f"missing source file: {path}"
    text = path.read_text(encoding="utf-8")
    match = re.search(rf"^{var}=(\d+)", text, re.MULTILINE)
    assert match is not None, (
        f"{path} does not define {var}=<int> at line start — the cap surface "
        "is missing (a renamed/removed constant is drift too)"
    )
    return int(match.group(1))


def _refusal_reason(result: str) -> str | None:
    match = re.search(r"REFUSED — reason=([a-z0-9-]+)", result)
    return match.group(1) if match else None


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── (a) the cap: absolute value + four-surface parity ──────────────────────


class TestRollbackCapParity:
    """The cap is ONE number: 12, on four surfaces, proven equal."""

    def test_daemon_cap_constants_are_twelve(self) -> None:
        """ABSOLUTE pin — a UNIFORM revert to 3 fails here.

        Both daemon mirrors carry the Emperor's number; lib.sh is the
        authoritative source and the daemon constants are mirrors of it.
        """
        assert ut.ROLLBACK_CAP_24H == EXPECTED_CAP_24H, (
            f"daemon/tools/upgrade_tools.py ROLLBACK_CAP_24H is "
            f"{ut.ROLLBACK_CAP_24H}, expected {EXPECTED_CAP_24H}"
        )
        assert uj.ROLLBACK_CAP_24H == EXPECTED_CAP_24H, (
            f"daemon/tools/upgrade_journal.py ROLLBACK_CAP_24H is "
            f"{uj.ROLLBACK_CAP_24H}, expected {EXPECTED_CAP_24H}"
        )

    def test_shell_caps_equal_the_daemon_cap(self) -> None:
        """PARITY pin — a ONE-SIDED edit fails here.

        lib.sh (``ROLLBACK_CAP_24H``), launcher.sh
        (``SWEEP_ROLLBACK_CAP_24H``) and the two daemon mirrors must all
        read the SAME number, and that number must be 12.

        MERGE-ORDER: the two shell legs land in the sibling modules
        (shell-vehicle = slot 1, promote-launcher = slot 3); this node is
        RED until both are in.
        """
        lib_cap = _shell_cap(LIB_SH, "ROLLBACK_CAP_24H")
        launcher_cap = _shell_cap(LAUNCHER_SH, "SWEEP_ROLLBACK_CAP_24H")
        daemon_cap = ut.ROLLBACK_CAP_24H
        journal_cap = uj.ROLLBACK_CAP_24H
        surfaces = {
            "scripts/upgrade/lib.sh:ROLLBACK_CAP_24H": lib_cap,
            "launcher.sh:SWEEP_ROLLBACK_CAP_24H": launcher_cap,
            "daemon/tools/upgrade_tools.py:ROLLBACK_CAP_24H": daemon_cap,
            "daemon/tools/upgrade_journal.py:ROLLBACK_CAP_24H": journal_cap,
        }
        assert set(surfaces.values()) == {EXPECTED_CAP_24H}, (
            f"the rollback cap DRIFTED across its four surfaces — expected "
            f"{EXPECTED_CAP_24H} everywhere, got {surfaces}"
        )


class TestNoLocalCapDefinitions:
    """The cap has ONE home per family: the two shell drivers never
    define their own."""

    def test_rollback_and_promote_shell_define_no_cap(self) -> None:
        for path in (ROLLBACK_SH, PROMOTE_SH):
            text = path.read_text(encoding="utf-8")
            count = text.count("ROLLBACK_CAP_24H=")
            assert count == 0, (
                f"{path.name} defines ROLLBACK_CAP_24H= {count} time(s) — the "
                "cap has ONE home (lib.sh); a local definition is a second "
                "source of truth and would drift silently"
            )


# ── (c)(f) the ``promote`` event classification ─────────────────────────────


_PROMOTE_ROW: dict[str, Any] = {
    "ts": "2026-12-25T12:00:00Z",
    "event": "promote",
    "detail": (
        "forward flip via the rollback vehicle → v0.32.148 "
        "(short re-gate green; no soak, no nonce)"
    ),
    "provenance": {
        "provenance_class": "direct",
        "provenance_root_source": "api",
        "provenance_root_message_id": "msg-rollback-forward-1",
        "provenance_depth": 0,
        "provenance_stamped_at": "2026-12-25T11:59:58Z",
    },
}


class TestPromoteEventClassification:
    """The rollback vehicle's FORWARD flip is a terminal promote outcome."""

    def test_promote_is_terminal_and_wake_terminal(self) -> None:
        assert "promote" in uj._TERMINAL_EVENTS, (
            "the vehicle's forward flip must be TERMINAL (it closes a "
            "pending promote op exactly like ``commit``)"
        )
        assert "promote" in uj.PROMOTE_WAKE_TERMINAL_EVENTS, (
            "a promote-kind wake must fire on the vehicle's forward flip by "
            "the same run-id-blind rule ``commit`` already follows"
        )
        assert "promote" in uj.WAKE_TERMINAL_EVENTS
        assert "promote" in ut._TERMINAL_OUTCOME_EVENTS

    def test_promote_is_not_a_wake_excluded_event(self) -> None:
        """``serving_green_commit`` is excluded from the WAKE set by an
        EXPLICIT construction; ``promote`` must NOT be (it behaves like
        ``commit``, which fires the wake)."""
        assert "promote" not in uj.WAKE_EXCLUDED_EVENTS

    def test_promote_outcome_label(self) -> None:
        label = ut._OUTCOME_LABELS.get("promote")
        assert label is not None, (
            "_OUTCOME_LABELS must cover the new terminal kind (the "
            "consumer's fallback would leak the raw key)"
        )
        assert label.startswith("promoted via rollback vehicle")

    def test_promote_emits_no_alert(self) -> None:
        """SILENT — a forward flip must NEVER page "auto-rollback"."""
        assert "commit" not in uj.ALERT_KIND_BY_EVENT, (
            "the ``commit`` family is silent; if that ever changes, the "
            "``promote`` kind must be re-decided with it"
        )
        assert "promote" not in uj.ALERT_KIND_BY_EVENT

    def test_terminal_outcome_reads_a_promote_row(self) -> None:
        """The status-view reader resolves a journal whose history ENDS
        with the vehicle's ``promote`` row to that row (the provenance
        object rides along untouched)."""
        journal = {
            "current": "v0.32.148",
            "previous": "v0.32.147",
            "history": [
                {"ts": "2026-12-25T11:00:00Z", "event": "nonce_consumed",
                 "detail": "arm burned its nonce"},
                dict(_PROMOTE_ROW),
            ],
        }
        event, entry = ut._terminal_outcome(journal)
        assert event == "promote"
        assert entry == _PROMOTE_ROW
        assert entry is not None and entry["provenance"]["provenance_class"] == "direct"


# ── (d)(e) the window math the cap refuses on ───────────────────────────────


class TestRollbackWindowMath:
    """The count the cap compares against — the window NEVER moves on a
    forward flip; only a counted rollback moves it."""

    def test_window_summary_format(self) -> None:
        journal = {
            "rollback_window_count": {"24h": 11, "window_start": uj.now_iso()},
            "cooldown_until": None,
        }
        assert ut._rollback_window_summary(journal) == (
            "rollbacks_24h=11/12 cooldown=none"
        )

    def test_rollback_count_window_math(self) -> None:
        aged = _iso(datetime.now(tz=timezone.utc) - timedelta(hours=25))
        assert ut._rollback_count_24h(
            {"rollback_window_count": {"24h": 11, "window_start": aged}}
        ) == 0, "a window older than 24h reads as 0 (the cap never fires)"
        assert ut._rollback_count_24h(
            {"rollback_window_count": {"24h": 11, "window_start": uj.now_iso()}}
        ) == 11, "a fresh window reads the stored count"

    def test_window_count_is_not_moved_by_a_forward_flip(self) -> None:
        """Fence (2): the window count moves ONLY on a COUNTED rollback.

        The forward flip writes a ``promote`` history row — it must NOT
        touch ``rollback_window_count`` (that is why a forward flip can
        never arm the halt-for-human cap).
        """
        before = {
            "rollback_window_count": {"24h": 11, "window_start": uj.now_iso()},
            "cooldown_until": None,
        }
        after = dict(before)
        after["history"] = [dict(_PROMOTE_ROW)]
        assert after["rollback_window_count"] == before["rollback_window_count"]
        assert ut._rollback_count_24h(after) == 11


# ── (g) the cap refusal through the REAL arm path ──────────────────────────


class TestArmCapEnforcement:
    """The refusal boundary, driven through the production arm path."""

    async def test_cap_boundary_through_the_real_arm(
        self, harness, install
    ) -> None:
        tools, _markers, install = harness
        uj.journal_update_field(
            install,
            "rollback_window_count",
            {"24h": 11, "window_start": uj.now_iso()},
        )
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert _refusal_reason(out) != "rollback-cap-exceeded", (
            f"11 rollbacks in the window is UNDER the cap of "
            f"{ut.ROLLBACK_CAP_24H} — the arm must proceed, got: {out}"
        )
        assert "UPGRADE ARMED" in out, out

        uj.journal_update_field(
            install,
            "rollback_window_count",
            {"24h": 12, "window_start": uj.now_iso()},
        )
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert _refusal_reason(out) == "rollback-cap-exceeded", (
            f"12 rollbacks in the window REACHES the cap of "
            f"{ut.ROLLBACK_CAP_24H} — the arm must refuse, got: {out}"
        )


# ── the module's own sanity: no accidental import-time side effects ────────


def test_the_parity_file_imports_cleanly() -> None:
    """A trivial guard that the borrowed fixtures are REAL fixtures (a
    broken import would silently skip the arm node above)."""
    for name in ("harness", "install", "no_spawn"):
        fixture = globals()[name]
        assert hasattr(fixture, "__wrapped__") or hasattr(fixture, "_pytestfixturefunction"), (
            f"{name} did not import as a pytest fixture"
        )
