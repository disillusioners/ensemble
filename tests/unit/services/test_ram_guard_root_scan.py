# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""(e) — the ROOT-FS-SCAN tripwire (``command_is_root_fs_scan`` + ``prepare_spawn``).

**What this pins.**  A ROOT-WIDE RECURSIVE scan (``grep -rl <pat> /``,
``rg <pat> /``, ``ag <pat> /``, ``find / …``) is REFUSED before the spawn
with the typed reason ``root-fs-scan-refused`` — the incident shape (a
``/bin/sh -c`` pipeline) included.  Every NON-root search stays ALLOWED
(the negative controls), and the refusal is scoped to the ROOT ONLY:
``/proc`` and ``/sys`` are NOT refused (that question is pending with
the operator).

**F1 — rg / ag / find traverse BY DEFAULT.**  Only GNU grep needs an
explicit recursion flag (``-r`` / ``-R`` / ``--recursive`` /
``-d recurse``); for the others the ROOT OPERAND alone is the offence.

**Recursion model.**  Interpreter ``-c`` scripts, ``eval`` arguments and
command substitutions are chased to the tripwire's own depth cap; a root
scan inside them is still refused.

**House fences:** pure predicate — no subprocess, no signal, no host
read.  ``prepare_spawn`` is driven with a guard whose every method
RAISES, so a refusal is proven to happen BEFORE the admission.
"""

from __future__ import annotations

import pytest

from daemon.services.ram_guard import spawn as spawn_module
from daemon.services.ram_guard.errors import PRE_SPAWN_REFUSAL_REASONS
from daemon.services.ram_guard.reasons import (
    REASON_ROOT_FS_SCAN_REFUSED,
    REASON_SET,
)
from daemon.services.ram_guard.spawn import (
    command_is_root_fs_scan,
    prepare_spawn,
)

#: A NON-root search root — the negative controls' operand.
WORKTREE = "/home/nea/ensemble-src-wt-ramguard-cancel-unit-stop"


class TestTheDetectorRefusesRootWideRecursiveScans:
    """B4 — the mandated shapes, the incident pipeline, and F1."""

    @pytest.mark.parametrize(
        "command",
        [
            "grep -rl needle /",
            "grep -Rl needle /",
            "grep --recursive -l needle /",
            "grep -rln needle //",
            "grep -rl needle /./",
            "grep -rl needle / --include=*.py",
            "grep -rl --include '*.py' needle /",
            "grep -d recurse -l needle /",
            "grep --directories=recurse -l needle /",
            # The LIST (argv) form — the same command, the same refusal.
            ["grep", "-rl", "needle", "/"],
        ],
    )
    def test_recursive_grep_over_the_root_is_refused(self, command):
        assert command_is_root_fs_scan(command) != ""

    @pytest.mark.parametrize(
        "command",
        [
            "rg needle /",
            "rg -j4 needle /",
            "rg --glob '*.py' needle /",
            ["rg", "needle", "/"],
            "ag needle /",
            ["ag", "needle", "/"],
            "find / -name x",
            "find -L / -name x",
            "find -O3 / -name x",
            "find // -name x",
            ["find", "/", "-name", "x"],
        ],
    )
    def test_default_traversing_tools_over_the_root_are_refused(self, command):
        """F1 — rg / ag / find traverse BY DEFAULT: no flag is required."""
        assert command_is_root_fs_scan(command) != ""

    @pytest.mark.parametrize(
        "command",
        [
            # The incident shape (2026-12-21): the root scan hides in a
            # /bin/sh -c pipeline with a redirect and two more stages.
            "/bin/sh -c 'grep -rl \"x\" / 2>/dev/null | grep -v /proc/ | head -40'",
            "sh -c 'grep -rl x /'",
            "bash -lc 'grep -rl x /'",
            "sudo -n grep -rl x /",
            "env -u FOO grep -rl x /",
            "xargs grep -rl x /",
            "echo $(grep -rl x /)",
            "echo `grep -rl x /`",
            "eval 'grep -rl x /'",
            # A later segment — the shell runs it after the first.
            "echo hi; grep -rl x /",
            "echo hi && rg x /",
            "true || find / -name x",
            # An interpreter whose SCRIPT FILE is not modelled, with the
            # scan in its ARGUMENT substitution.
            "sh script.sh $(grep -rl x /)",
        ],
    )
    def test_a_root_scan_hidden_in_a_modelled_class_is_refused(self, command):
        assert command_is_root_fs_scan(command) != ""

    @pytest.mark.parametrize(
        "command",
        [
            # The mandated negative control: the SAME recursive grep over
            # a NON-root tree is ALLOWED.
            f"grep -rl needle {WORKTREE}/daemon",
            f"rg needle {WORKTREE}/x",
            f"ag needle {WORKTREE}/x",
            f"find {WORKTREE} -name x",
            # The mandated shape.
            "find . -name x",
            "find . -maxdepth 2 -name x",
            # grep WITHOUT a recursion flag does not traverse.
            "grep -l needle /",
            "grep needle file.txt",
            # The PATTERN is the only non-option operand ⇒ the search root
            # is the CWD, not /.
            "rg /",
            "ag /",
            "grep -r /",
            "rg -e / .",
            "grep -r --regexp / .",
            # A value letter owns the rest of its cluster: -er is -e r.
            "grep -er x /",
            # Scope (D): the ROOT ONLY — /proc and /sys are NOT refused.
            "grep -rl needle /proc",
            "grep -rl needle /sys",
            "rg needle /proc",
            "find /proc -name x",
            # Not a search tool.
            "ls /",
            "cat /etc/hostname",
            "echo /",
            # A pipeline whose only / is a DATA argument of a non-tool.
            "head -40 /proc/self/status | grep -v /proc/ | wc -l",
        ],
    )
    def test_non_root_and_non_recursive_shapes_are_allowed(self, command):
        assert command_is_root_fs_scan(command) == ""


class TestTheRefusalIsWiredIntoPrepareSpawn:
    """The typed reason rides ``prepare_spawn`` — BEFORE the admission."""

    class _TripGuard:
        """A guard whose EVERY method raises — it must never be reached."""

        def admit(self, **_kwargs):
            raise AssertionError("the admission ran for a refused root scan")

        def resolve_enforcer(self, _mode=None):
            raise AssertionError("the enforcer ran for a refused root scan")

    def test_a_root_scan_is_refused_before_the_admission(self):
        prepared = prepare_spawn(
            guard=self._TripGuard(),
            tracking_id="t-root-scan",
            instance_id="i-1",
            lane="bash",
            command="grep -rl needle /",
        )
        assert prepared.admitted is False
        assert prepared.reason == REASON_ROOT_FS_SCAN_REFUSED

    def test_a_non_root_scan_is_not_refused_by_the_tripwire(self):
        """The negative control: the SAME shape over a non-root tree passes."""
        prepared = prepare_spawn(
            guard=None,
            tracking_id="t-not-root-scan",
            instance_id="i-1",
            lane="bash",
            command=f"grep -rl needle {WORKTREE}/daemon",
        )
        # guard=None ⇒ the guard is OFF ⇒ admitted with no containment;
        # the point is that the TRIPWIRE did not refuse it.
        assert prepared.admitted is True
        assert prepared.reason != REASON_ROOT_FS_SCAN_REFUSED

    def test_the_reason_is_in_the_vocabulary(self):
        assert REASON_ROOT_FS_SCAN_REFUSED == "root-fs-scan-refused"
        assert REASON_ROOT_FS_SCAN_REFUSED in REASON_SET
        assert REASON_ROOT_FS_SCAN_REFUSED in PRE_SPAWN_REFUSAL_REASONS


class TestTheHelperSurfaceIsOneName:
    """F3 — ONE exported name; the alias cluster is gone."""

    def test_no_alias_cluster(self):
        for alias in (
            "command_root_fs_scan",
            "root_fs_scan",
            "is_root_fs_scan",
            "command_scans_root_fs",
        ):
            assert not hasattr(spawn_module, alias), alias
        assert "command_is_root_fs_scan" in spawn_module.__all__
