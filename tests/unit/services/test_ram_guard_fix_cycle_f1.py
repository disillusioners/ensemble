# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""FIX CLUSTER F1 (2026-12-08) — the STRUCTURAL turn.

The tripwire has been bypassed THREE TIMES IN THREE CYCLES (leading-token
only → first-position only → keyword/substitution blind).  It is now an
explicitly-documented UX/ACCIDENT guard, and the pins below cover the
accidental shapes an agent actually produces, the classes we DELIBERATELY do
not chase (and how they are made visible), the fence, and the ``ControlGroup``
read.
"""

from __future__ import annotations

import pytest

from daemon.services.ram_guard.platform import linux_cgroup
from daemon.services.ram_guard.spawn import (
    command_mints_unit,
    tripwire_coverage_flags,
)

MIB = 1024 * 1024


# ── rows 1-2 — the STRING/LIST asymmetry ──────────────────────────────────


def test_the_string_and_list_forms_behave_identically():
    """THE PIN (rows 1-2) — ``bash -c '…'`` as a STRING is treated like the
    LIST form.

    RED against the pre-fix tree: the quoted script was truncated to its
    first word by the whitespace split, so the payload inside it was never
    scanned — while the list form of the same command was refused.
    """
    as_string = "bash -c 'cd /tmp; systemd-run --unit=escape.service true'"
    as_list = ["bash", "-c", "cd /tmp; systemd-run --unit=escape.service true"]
    assert command_mints_unit(as_string), as_string
    assert command_mints_unit(as_list), as_list


# ── rows 9-11 — the substitutions and eval ────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("echo $(systemd-run --unit=escape.service true)", id="dollar"),
        pytest.param("echo `systemd-run --unit=escape.service true`", id="backtick"),
        pytest.param(
            "eval 'systemd-run --unit=escape.service true'", id="eval"
        ),
    ],
)
def test_the_substitutions_are_recursed_into(command):
    """THE PIN (rows 9-11) — a payload hidden in a substitution is seen."""
    assert command_mints_unit(command), command


# ── rows 12-15 — the wrapper grammars ─────────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("timeout 5s systemd-run true", id="timeout-duration"),
        pytest.param("command -p systemd-run true", id="command-p"),
        pytest.param("xargs -E END systemd-run true", id="xargs-E"),
        pytest.param("env - systemd-run true", id="env-dash"),
    ],
)
def test_the_wrapper_grammars_are_right(command):
    """THE PIN (rows 12-15) — the value-taking flags consume their value
    and nothing more, and the bare ``-`` is an operand."""
    assert command_mints_unit(command), command


# ── row 16 — the OPEN wrapper set ─────────────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("setsid systemd-run true", id="setsid"),
        pytest.param("ionice -c 3 systemd-run true", id="ionice"),
        pytest.param("chrt 5 systemd-run true", id="chrt"),
        pytest.param("taskset -c 0 systemd-run true", id="taskset"),
        pytest.param("unshare --fork systemd-run true", id="unshare"),
        pytest.param("runuser -u nobody -- systemd-run true", id="runuser"),
        pytest.param("busybox systemd-run true", id="busybox"),
        pytest.param("flock -n systemd-run true", id="flock"),
    ],
)
def test_an_unrecognised_leading_token_is_treated_as_a_wrapper(command):
    """THE PIN (row 16) — the wrapper set is OPEN.

    RED against the pre-fix tree: the set was a closed allowlist, so every
    one of these bypassed the tripwire.
    """
    assert command_mints_unit(command), command


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("echo systemd-run", id="echo"),
        pytest.param("grep systemd-run docs.md", id="grep"),
        pytest.param("cat docs.md | grep systemd-run", id="piped-grep"),
    ],
)
def test_the_open_wrapper_set_keeps_the_ruling_allow_cases(command):
    """The ruling's ALLOW cases survive the OPEN wrapper set."""
    assert not command_mints_unit(command), command


# ── the classes we DELIBERATELY do not chase — pinned, not accidental ─────


def test_a_shell_keyword_command_is_allowed_and_REPORTED():
    """THE PIN (rows 3-8) — the keyword classes are NOT chased; they are
    REPORTED.

    RED against a silent implementation: the documented behaviour is that
    the command is allowed AND the coverage limit is visible.
    """
    command = "if true; then echo hi; fi"
    assert not command_mints_unit(command), command
    assert "shell-keyword" in tripwire_coverage_flags(command), (
        tripwire_coverage_flags(command)
    )


def test_a_deep_substitution_is_allowed_and_REPORTED():
    """THE PIN — a substitution past the depth cap is reported.

    The cap is 2: a chain of three is still SCANNED (and refused), a
    chain of four is past the cap — the payload is not seen, and the
    coverage limit is REPORTED instead of being silently unscanned.
    """
    within = "echo $(echo $(systemd-run true))"
    assert command_mints_unit(within), within
    assert "command-substitution" not in tripwire_coverage_flags(within)

    beyond = "echo $(echo $(echo $(systemd-run true))))"
    assert not command_mints_unit(beyond), beyond
    flags = tripwire_coverage_flags(beyond)
    assert "command-substitution" in flags, flags


def test_a_plain_command_reports_no_coverage_flags():
    """A command with no unmodelled class reports nothing."""
    assert tripwire_coverage_flags("echo hi") == []
    assert tripwire_coverage_flags(["echo", "hi"]) == []


# ── (F) the fence covers BOTH buses ───────────────────────────────────────


def test_the_fence_denies_both_buses():
    """THE PIN (F) — the fence denies the SYSTEM bus AND the user bus.

    Probe P2b (2026-12-08, disposable units on this host): the system bus
    → "Failed to connect to bus: Permission denied"; the user bus → the
    socket path is denied too.  Probe P1 (``PrivateUsers=yes``) did NOT
    deny minting — the polkit grant rests on the caller's uid, which the
    namespace preserves.
    """
    argv = linux_cgroup.build_service_argv(
        tracking_id="t-1",
        argv=["/bin/true"],
        memory_max_bytes=64 * MIB,
        deny_unit_spawn=True,
        uid=1000,
        # W4: the fence is ENFORCED on the legacy system bus only; the
        # user bus refuses it (accepted-but-not-enforced).
        bus="system",
    )
    assert "--property=InaccessiblePaths=-/run/dbus" in argv, argv
    assert "--property=InaccessiblePaths=-/run/user/1000/bus" in argv, argv


def test_the_fence_is_off_by_default():
    """The default is OFF (the Emperor's ruling) — the knob's opt-in."""
    argv = linux_cgroup.build_service_argv(
        tracking_id="t-1",
        argv=["/bin/true"],
        memory_max_bytes=64 * MIB,
        deny_unit_spawn=False,
    )
    assert not any("InaccessiblePaths" in item for item in argv), argv


# ── (C) the cgroup path is READ from the unit's own ControlGroup ──────────


class _Completed:
    def __init__(self, stdout: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.stderr = ""
        self.returncode = returncode


def test_the_cgroup_path_is_read_from_the_controlgroup_property(tmp_path):
    """THE PIN (C) — the path comes from the unit's OWN property.

    RED against a revert to the DERIVATION: the derived path
    (``/system.slice/<unit>``) is wrong for any other slice, and a miss
    was SILENT — ``unit_alive`` said "gone" and the reservation was
    released while the payload ran.
    """
    cgroup_root = tmp_path / "cgroup"
    unit_dir = cgroup_root / "custom.slice" / "weird-name.service"
    unit_dir.mkdir(parents=True)

    def runner(argv, timeout=None):
        assert "ControlGroup" in argv, argv
        return _Completed(stdout="/custom.slice/weird-name.service\n")

    resolved = linux_cgroup._cgroup_dir_for(
        "ensemble-exec-t-1.service", cgroup_root, runner=runner
    )
    assert resolved == unit_dir, resolved


def test_a_controlgroup_miss_is_logged_not_silent(tmp_path, caplog):
    """THE PIN (C, b) — a miss is LOGGED, never a silent ``None``.

    The LEVEL moved in fix cluster G (M2): the read sat on the 1 Hz hot
    path and a garbage-collected unit lingering in the registry produced
    ONE ERROR PER SECOND PER RECORD.  A vanished unit is a FACT, not a
    fault ⇒ the miss is a WARNING — and it is COUNTED (the cache's
    ``misses``), which the fix-cluster-G pins assert.
    """
    import logging

    def runner(argv, timeout=None):
        return _Completed(stdout="\n")

    with caplog.at_level(logging.WARNING, logger="daemon.services.ram_guard.platform.linux_cgroup"):
        resolved = linux_cgroup._cgroup_dir_for(
            "ensemble-exec-t-1.service", tmp_path / "cgroup", runner=runner
        )
    assert resolved is None
    assert any("ControlGroup" in message for message in caplog.messages), (
        caplog.messages
    )
    levels = [record.levelno for record in caplog.records]
    assert logging.WARNING in levels
    assert logging.ERROR not in levels
