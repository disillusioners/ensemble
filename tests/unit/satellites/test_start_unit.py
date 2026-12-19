"""Unit tests for the USER-BUS transient start (D1/D6 + §15b pivot).

All subprocess execution is FAKE (injected ``run_fn``) — no systemd-run, no
systemctl, no bus contact. The assertions pin the pivot contract: ``--user``,
the ``@<token>`` unit, ``--collect``, ``Restart=no``, the full designed
property list MINUS the EXEC-REFUSED four (disclosed), NO
``User=``/``--uid``/``--gid``, NO ``--wait``, EXACTLY ONE non-secret
``--setenv=ENSEMBLE_SELF_ENV=<env>`` (D11) and nothing else, and the explicit
bus env.
"""

from __future__ import annotations

import asyncio
import logging
import os

import pytest

from daemon.satellites.start_unit import (
    DESIGNED_UNIT_PROPERTIES,
    SYSTEMCTL_BIN,
    SYSTEMD_RUN_BIN,
    UNIT_TEMPLATE,
    USER_BUS_EXEC_REFUSED,
    USER_BUS_NOT_ENFORCED_MOUNTNS,
    UnitState,
    _default_run,
    _trunc,
    build_systemd_run_argv,
    call_env,
    classify_start_failure,
    query_unit_state,
    reset_failed_user,
    systemd_run_user,
)

TOKEN = "dev-fenced-rig"  # FENCED token only — never live/env tokens
INSTALL = "/opt/ens"
EXECSTART = (f"{INSTALL}/releases/v1.0.0/ensemble-prod", "satellite-exec")
UNIT = f"ensemble-satellite-views@{TOKEN}.service"


def _plan(**overrides):
    kwargs = dict(env_token=TOKEN, execstart=EXECSTART, install_dir=INSTALL)
    kwargs.update(overrides)
    return build_systemd_run_argv(**kwargs)


def _p_values(argv: list[str]) -> list[str]:
    return [argv[index + 1] for index, token in enumerate(argv[:-1]) if token == "-p"]


# ── argv shape ───────────────────────────────────────────────────────────


def test_argv_user_bus_shape():
    argv = _plan().argv
    assert argv[0] == SYSTEMD_RUN_BIN == "/usr/bin/systemd-run"
    assert argv[1] == "--user"
    assert argv[2] == f"--unit={UNIT}"
    assert UNIT_TEMPLATE.format(env_token=TOKEN) == UNIT
    assert "--collect" in argv
    assert "--property=Restart=no" in argv
    p_values = _p_values(argv)
    assert p_values[0] == f"WorkingDirectory={INSTALL}"
    separator = argv.index("--")
    assert argv[separator + 1:] == list(EXECSTART)
    assert argv[-1] == "satellite-exec"


def test_argv_never_carries_user_uid_gid_or_setenv():
    # B3: no User=/--uid/--gid/--wait EVER; every ``--setenv`` is forbidden
    # EXCEPT (at most) exactly one ``--setenv=ENSEMBLE_SELF_ENV=<env>``.
    argv = _plan(self_env="dev-fenced-rig").argv
    for forbidden_exact in ("--uid", "--gid", "--wait", "-u", "--gid=", "--uid="):
        assert not any(
            token == forbidden_exact or token.startswith(forbidden_exact + "=")
            for token in argv
        ), forbidden_exact
    assert not any(token.startswith("User=") for token in argv)
    setenv_tokens = [token for token in argv if token.startswith("--setenv")]
    assert setenv_tokens == ["--setenv=ENSEMBLE_SELF_ENV=dev-fenced-rig"]
    # And with no self_env supplied: NO --setenv at all.
    assert not [t for t in _plan().argv if t.startswith("--setenv")]


def test_argv_self_env_is_the_one_non_secret_setenv():
    """B3/D11: the disclosure records ``self_env`` (non-secret) and no secret
    value ever appears in argv — the single --setenv carries only the marker."""
    plan = _plan(self_env="live")
    assert plan.disclosure["self_env"] == "live"
    assert plan.argv.count("--setenv=ENSEMBLE_SELF_ENV=live") == 1
    argv_text = " ".join(plan.argv)
    for secret_marker in ("POSTGRES_PASSWORD", "SYSTEM_ENCRYPTION_KEY", "OPENAI_API_KEY", "PASSWORD="):
        assert secret_marker not in argv_text
    # Default plan: the disclosure carries self_env=None (absent marker).
    assert _plan().disclosure["self_env"] is None


def test_self_env_validation_rejects_bad_values():
    with pytest.raises(ValueError):
        _plan(self_env="")
    with pytest.raises(ValueError):
        _plan(self_env="   ")
    with pytest.raises(ValueError):
        _plan(self_env="live demo")
    with pytest.raises(ValueError):
        _plan(self_env="A=B")


def test_designed_properties_passed_minus_exec_refused():
    plan = _plan()
    p_values = _p_values(plan.argv)
    unit_props = [prop for prop in p_values if not prop.startswith("WorkingDirectory=")]
    keys = {prop.split("=", 1)[0] for prop in unit_props}

    # ReadWritePaths is resolved with the install data dir.
    assert f"ReadWritePaths={INSTALL}/data" in unit_props

    for designed in DESIGNED_UNIT_PROPERTIES:
        key = designed.split("=", 1)[0]
        if key in USER_BUS_EXEC_REFUSED:
            assert key not in keys, f"{key} must be dropped on the user bus"
        else:
            assert key in keys, f"{key} must be carried verbatim"

    # The four EXEC-REFUSED properties are absent from argv.
    for exec_refused in ("PrivateDevices", "ProtectKernelModules", "ProtectKernelLogs", "CapabilityBoundingSet"):
        assert exec_refused not in keys
    assert "CapabilityBoundingSet=" not in unit_props


def test_full_designed_list_is_kept_in_the_spec():
    keys = {prop.split("=", 1)[0] for prop in DESIGNED_UNIT_PROPERTIES}
    for expected in (
        "NoNewPrivileges",
        "ProtectSystem",
        "ProtectHome",
        "ReadWritePaths",
        "PrivateTmp",
        "PrivateDevices",
        "ProtectKernelTunables",
        "ProtectKernelModules",
        "ProtectKernelLogs",
        "ProtectControlGroups",
        "RestrictAddressFamilies",
        "RestrictNamespaces",
        "RestrictRealtime",
        "RestrictSUIDSGID",
        "LockPersonality",
        "SystemCallArchitectures",
        "CapabilityBoundingSet",
        "UMask",
        "MemorySwapMax",
        "MemoryHigh",
        "MemoryMax",
        "CPUQuota",
        "TimeoutStopSec",
        "StandardOutput",
    ):
        assert expected in keys, expected
    # H2 REAL closure pin (replaces the set-theory tautology): the designed
    # spec is exactly what the user-bus call PASSES ∪ what it DISCLOSES as
    # dropped — every key accounted for, nothing extra, nothing hidden. (The
    # literal `keys == designed - refused` is false HERE by construction:
    # the spec deliberately KEEPS the exec-refused four — they are dropped
    # only at the call.)
    plan = _plan()
    passed_keys = {
        prop.split("=", 1)[0]
        for prop in _p_values(plan.argv)
        if not prop.startswith("WorkingDirectory=")
    }
    dropped_keys = {item["property"] for item in plan.disclosure["dropped_exec_refused"]}
    assert passed_keys == keys - set(USER_BUS_EXEC_REFUSED)
    assert dropped_keys == set(USER_BUS_EXEC_REFUSED)
    assert keys == passed_keys | dropped_keys


def test_disclosure_lists_dropped_and_not_enforced():
    disclosure = _plan().disclosure
    assert disclosure["unit_name"] == UNIT
    assert disclosure["user_bus"] is True
    assert len(disclosure["designed"]) == len(DESIGNED_UNIT_PROPERTIES)
    assert any(prop.startswith(f"ReadWritePaths={INSTALL}/data") for prop in disclosure["designed"])

    dropped = disclosure["dropped_exec_refused"]
    assert {item["property"] for item in dropped} == set(USER_BUS_EXEC_REFUSED)
    assert all(item["reason"] == "user-bus EXEC-REFUSED 218/CAPABILITIES" for item in dropped)
    assert all(item["value"] is not None for item in dropped)

    assert set(disclosure["passed_but_not_enforced_mountns"]) == set(USER_BUS_NOT_ENFORCED_MOUNTNS)
    assert disclosure["reason"]


def test_manifest_resource_override():
    plan = _plan(manifest={"resources": {"memory_high": "2G", "memory_max": "3G", "cpu_quota": "150%"}})
    p_values = _p_values(plan.argv)
    assert "MemoryHigh=2G" in p_values
    assert "MemoryMax=3G" in p_values
    assert "CPUQuota=150%" in p_values


def test_validation_rejects_bad_inputs():
    with pytest.raises(ValueError):
        _plan(env_token="bad token with spaces")
    with pytest.raises(ValueError):
        _plan(env_token="")
    with pytest.raises(ValueError):
        _plan(execstart=())
    with pytest.raises(ValueError):
        _plan(execstart=("/opt/ens/ensemble-prod", ""))
    with pytest.raises(ValueError):
        _plan(install_dir="")


# ── call_env ─────────────────────────────────────────────────────────────


def test_call_env_sets_the_bus_explicitly():
    env = call_env()
    assert set(env) == {"XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "PATH"}
    uid = os.getuid()
    assert env["XDG_RUNTIME_DIR"] == f"/run/user/{uid}"
    assert env["DBUS_SESSION_BUS_ADDRESS"] == f"unix:path=/run/user/{uid}/bus"
    assert env["PATH"]


def test_call_env_uid_override():
    env = call_env(uid=1234)
    assert env["XDG_RUNTIME_DIR"] == "/run/user/1234"
    assert env["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/run/user/1234/bus"


# ── classify_start_failure ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "stderr",
    [
        # B1 REPIN: the REAL stderr captured from the gate (systemd 255 client).
        "Failed to start transient service unit: Unit ensemble-satellite-views@x.service "
        "was already loaded or has a fragment file.",
        "Failed to start transient service unit: Unit ensemble-satellite-views@x.service already exists.",
        "org.freedesktop.systemd1.AlreadyExists: Unit is already there",
    ],
)
def test_classify_already_exists(stderr):
    assert classify_start_failure(1, stderr) == "already-exists"


@pytest.mark.parametrize(
    "stderr",
    [
        # S4: a bare ``unit name`` mention is NOT the lost-race shape — it is
        # a start refusal (``other`` ⇒ alarm), never a silent lost-race.
        "Invalid unit name ensemble-satellite-views@x.service",
        "Unit name ensemble-satellite-views@x.service is reserved",
    ],
)
def test_classify_unit_name_without_already_exists_is_other(stderr):
    assert classify_start_failure(1, stderr) == "other"


@pytest.mark.parametrize(
    "stderr",
    [
        "Failed to start transient service unit: Access denied",
        "Interactive authentication required. polkit refused",
        "Permission denied",
    ],
)
def test_classify_polkit_denied(stderr):
    assert classify_start_failure(1, stderr) == "polkit-denied"


@pytest.mark.parametrize(
    "stderr",
    [
        "Failed to connect to bus: No such file or directory",
        "org.freedesktop.DBus.Error.FileNotFound: /run/user/1000/bus",
        "dbus-broker exited unexpectedly",
    ],
)
def test_classify_bus_unavailable(stderr):
    assert classify_start_failure(1, stderr) == "bus-unavailable"


def test_classify_incidental_dbus_mention_is_other():
    # S3: a bare ``dbus`` substring (none of the three bus-shape tokens) is
    # NOT bus-unavailable — it falls through to ``other`` (start-refused +
    # alarm path).
    assert classify_start_failure(1, "dbus library symbol lookup warning") == "other"


def test_classify_binary_missing():
    assert classify_start_failure(203, "whatever") == "binary-missing"
    assert classify_start_failure(1, "systemd-run: command not found") == "binary-missing"


def test_classify_exec_refused_218():
    assert classify_start_failure(218, "") == "exec-refused-218"
    assert classify_start_failure(1, "Failed at step CAPABILITIES spawning ...") == "exec-refused-218"


def test_classify_other_and_ok():
    assert classify_start_failure(1, "something entirely unexpected") == "other"
    assert classify_start_failure(0, "") is None


# ── systemd_run_user (fake runner) ──────────────────────────────────────


async def test_systemd_run_user_ok():
    plan = _plan()
    seen: dict = {}

    async def run_fn(argv, env):
        seen["argv"] = list(argv)
        seen["env"] = dict(env or {})
        return 0, "", ""

    result = await systemd_run_user(plan, run_fn=run_fn)
    assert result.ok is True
    assert result.refused_reason is None
    assert seen["argv"] == plan.argv
    assert "XDG_RUNTIME_DIR" in seen["env"]


async def test_systemd_run_user_already_exists():
    plan = _plan()

    async def run_fn(argv, env):
        return 1, "", "Unit ensemble-satellite-views@x.service already exists."

    result = await systemd_run_user(plan, run_fn=run_fn)
    assert result.ok is False
    assert result.refused_reason == "already-exists"


async def test_systemd_run_user_binary_missing():
    plan = _plan()

    async def run_fn(argv, env):
        raise FileNotFoundError("no systemd-run")

    result = await systemd_run_user(plan, run_fn=run_fn)
    assert result.ok is False
    assert result.refused_reason == "binary-missing"


# ── query_unit_state ─────────────────────────────────────────────────────


async def test_query_unit_state_active():
    seen: dict = {}

    async def run_fn(argv, env):
        seen["argv"] = list(argv)
        seen["env"] = dict(env or {})
        return 0, (
            "LoadState=loaded\n"
            "ActiveState=active\n"
            "SubState=running\n"
            "ExecMainStatus=0\n"
            "MainPID=4321\n"
        ), ""

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.found is True
    assert state.active_state == "active"
    assert state.sub_state == "running"
    assert state.exec_main_status == 0
    assert state.main_pid == 4321
    assert seen["argv"][0] == SYSTEMCTL_BIN
    assert "--user" in seen["argv"]
    assert "--no-pager" in seen["argv"]
    assert seen["argv"][-1] == UNIT
    assert "--property=LoadState,ActiveState,SubState,ExecMainStatus,MainPID,FragmentPath,Transient" in seen["argv"]
    assert "XDG_RUNTIME_DIR" in seen["env"]


async def test_query_unit_state_parses_fragment_path():
    """B1: the REAL collision string is ambiguous by design — the FragmentPath
    property is the disambiguating fact (a static unit file under our name)."""
    async def run_fn(argv, env):
        return 0, (
            "LoadState=loaded\n"
            "ActiveState=inactive\n"
            "SubState=dead\n"
            "FragmentPath=/etc/systemd/user/ensemble-satellite-views@x.service\n"
        ), ""

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.fragment_path == "/etc/systemd/user/ensemble-satellite-views@x.service"


async def test_query_unit_state_parses_transient_yes():
    """G3 (fix round 5): ``Transient`` rides the SAME show read — yes ⇒ True
    (the unit is systemd-managed transient; any FragmentPath is the winner's
    snapshot, not a static unit file)."""
    async def run_fn(argv, env):
        return 0, (
            "LoadState=loaded\n"
            "ActiveState=active\n"
            "SubState=running\n"
            "FragmentPath=/run/user/1000/systemd/transient/ensemble-satellite-views@x.service\n"
            "Transient=yes\n"
        ), ""

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.transient is True
    assert state.found is True


async def test_query_unit_state_parses_transient_no():
    async def run_fn(argv, env):
        return 0, "LoadState=loaded\nActiveState=inactive\nSubState=dead\nTransient=no\n", ""

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.transient is False


@pytest.mark.parametrize("stdout", ["LoadState=loaded\nActiveState=active\n", "LoadState=loaded\nTransient=\n", "LoadState=loaded\nTransient=maybe\n"])
async def test_query_unit_state_transient_absent_or_unknown_is_none(stdout):
    """absent/unknown ⇒ None — never a guess; the caller falls back to the
    transient-root path rule (fail-closed)."""
    async def run_fn(argv, env):
        return 0, stdout, ""

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.transient is None


@pytest.mark.parametrize("line", ["FragmentPath=/dev/null\n", "FragmentPath=\n", ""])
async def test_query_unit_state_fragment_path_absent_or_devnull_is_none(line):
    async def run_fn(argv, env):
        return 0, "LoadState=loaded\nActiveState=active\nSubState=running\n" + line, ""

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.fragment_path is None


async def test_query_unit_state_not_found():
    async def run_fn(argv, env):
        return 0, "LoadState=not-found\nActiveState=inactive\nSubState=dead\n", ""

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.found is False


async def test_query_unit_state_command_failure():
    async def run_fn(argv, env):
        return 1, "", "Failed to connect to bus"

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.found is False


async def test_query_unit_state_exception():
    async def run_fn(argv, env):
        raise FileNotFoundError("no systemctl")

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.found is False


async def test_query_unit_state_main_pid_zero_is_none():
    async def run_fn(argv, env):
        return 0, "LoadState=loaded\nActiveState=inactive\nSubState=dead\nExecMainStatus=1\nMainPID=0\n", ""

    state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.found is True
    assert state.main_pid is None
    assert state.exec_main_status == 1


# ── M20: query failures are surfaced, not conflated with not-found ──────


async def test_query_unit_state_failure_surfaces_error(caplog):
    """M20: a non-zero systemctl rc keeps the found=False decision but now
    carries the failure (UnitState.error) and a warning with unit + rc +
    truncated stderr."""
    async def run_fn(argv, env):
        return 1, "", "Failed to connect to bus"

    with caplog.at_level(logging.WARNING, logger="daemon.satellites.start_unit"):
        state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.found is False
    assert state.error is not None
    assert "rc=1" in state.error
    assert "Failed to connect to bus" in state.error
    assert UNIT in caplog.text
    assert "unit state query failed" in caplog.text
    assert "rc=1" in caplog.text


async def test_query_unit_state_exception_surfaces_error(caplog):
    """M20: an OSError from the runner also surfaces unit + error."""
    async def run_fn(argv, env):
        raise FileNotFoundError("no systemctl")

    with caplog.at_level(logging.WARNING, logger="daemon.satellites.start_unit"):
        state = await query_unit_state(UNIT, run_fn=run_fn)
    assert state.found is False
    assert state.error is not None
    assert "FileNotFoundError" in state.error
    assert UNIT in caplog.text


def test_unit_state_error_field_is_positional_compatible():
    """M20: ``error`` is APPENDED with a default — existing positional /
    keyword constructions keep working, and a clean read has error=None.
    (B1: ``fragment_path`` is appended AFTER ``error`` — same guarantee.)"""
    st = UnitState(True)
    assert st.found is True
    assert st.error is None
    assert st.fragment_path is None
    st2 = UnitState(False, "inactive", "dead", 1, 5, "boom")
    assert st2.found is False
    assert st2.main_pid == 5
    assert st2.error == "boom"
    assert st2.fragment_path is None


def test_trunc_head_and_tail():
    """M20 helper: long blobs keep head AND tail (never a lone front-slice),
    stay one line, and short blobs pass through untouched."""
    blob = "A" * 150 + "MIDDLE" + "Z" * 150
    out = _trunc(blob, limit=40)
    assert out.startswith("A")
    assert out.endswith("Z")
    assert len(out) <= 40
    assert "\n" not in _trunc("one\ntwo\nthree")
    assert _trunc("short") == "short"
    assert _trunc("") == ""


# ── reset_failed_user ───────────────────────────────────────────────────


async def test_reset_failed_user_ok():
    seen: dict = {}

    async def run_fn(argv, env):
        seen["argv"] = list(argv)
        return 0, "", ""

    assert await reset_failed_user(UNIT, run_fn=run_fn) is True
    assert seen["argv"] == [SYSTEMCTL_BIN, "--user", "reset-failed", UNIT]


async def test_reset_failed_user_best_effort():
    async def run_fn(argv, env):
        raise FileNotFoundError("no systemctl")

    assert await reset_failed_user(UNIT, run_fn=run_fn) is False

    async def failing(argv, env):
        return 1, "", "error"

    assert await reset_failed_user(UNIT, run_fn=failing) is False


async def test_reset_failed_user_failure_is_warned_not_discarded(caplog):
    """M20: the reset-failed decision is unchanged (False on failure) but the
    failure is no longer silently discarded — a warning carries unit + rc +
    truncated stderr."""
    async def failing(argv, env):
        return 1, "", "reset exploded badly"

    with caplog.at_level(logging.WARNING, logger="daemon.satellites.start_unit"):
        assert await reset_failed_user(UNIT, run_fn=failing) is False
    assert UNIT in caplog.text
    assert "rc=1" in caplog.text
    assert "reset exploded badly" in caplog.text


# ── S5: timeout (rc 124) + cancellation reaping ─────────────────────────


async def test_systemd_run_user_timeout_records_unit_state():
    """rc 124 ⇒ the start job may have been queued: the best-effort state read
    is recorded on the call (via the same injected runner) — not a plain
    failure."""
    plan = _plan()
    calls: list = []

    async def run_fn(argv, env):
        calls.append(list(argv))
        if argv[0] == SYSTEMD_RUN_BIN:
            return 124, "", "timeout"
        return 0, (
            "LoadState=loaded\n"
            "ActiveState=inactive\n"
            "SubState=dead\n"
        ), ""

    result = await systemd_run_user(plan, run_fn=run_fn)
    assert result.returncode == 124
    assert result.ok is False
    assert result.refused_reason == "other"  # today's classification kept
    assert result.unit_state is not None
    assert result.unit_state.found is True
    assert result.unit_state.active_state == "inactive"
    # the query ran through the injected runner, against the plan's unit
    assert len(calls) == 2
    assert calls[1][0] == SYSTEMCTL_BIN
    assert calls[1][-1] == UNIT


async def test_systemd_run_user_timeout_active_state_is_success():
    """A timeout whose state read shows the unit ACTIVE means the start
    landed: ok=True / refused_reason=None, with the state recorded."""
    plan = _plan()

    async def run_fn(argv, env):
        if argv[0] == SYSTEMD_RUN_BIN:
            return 124, "", "timeout"
        return 0, (
            "LoadState=loaded\n"
            "ActiveState=active\n"
            "SubState=running\n"
            "MainPID=77\n"
        ), ""

    result = await systemd_run_user(plan, run_fn=run_fn)
    assert result.returncode == 124
    assert result.ok is True
    assert result.refused_reason is None
    assert result.unit_state is not None
    assert result.unit_state.active_state == "active"
    assert result.unit_state.main_pid == 77


async def test_systemd_run_user_timeout_unit_name_from_argv_fallback():
    """With no disclosure unit_name, the query target falls back to argv's
    ``--unit=`` value."""
    from daemon.satellites.start_unit import ArgvPlan

    plan = ArgvPlan(
        argv=[SYSTEMD_RUN_BIN, "--user", f"--unit={UNIT}", "--", "/bin/true"],
        disclosure={},
    )
    seen: dict = {}

    async def run_fn(argv, env):
        if argv[0] == SYSTEMD_RUN_BIN:
            return 124, "", "timeout"
        seen["query_argv"] = list(argv)
        return 0, "LoadState=not-found\n", ""

    result = await systemd_run_user(plan, run_fn=run_fn)
    assert result.unit_state is not None
    assert result.unit_state.found is False
    assert seen["query_argv"][-1] == UNIT


class _FakeSubprocess:
    """Fake ``asyncio`` subprocess for the cancellation-reap test."""

    def __init__(self) -> None:
        self.killed = False
        self.waited = False
        self.reaped_order: list[str] = []

    async def communicate(self):
        raise asyncio.CancelledError()

    def kill(self) -> None:
        self.killed = True
        self.reaped_order.append("kill")

    async def wait(self) -> int:
        self.waited = True
        self.reaped_order.append("wait")
        return -9


async def test_default_run_reaps_client_on_cancellation(monkeypatch):
    """S5(b): a cancelled ensure must not orphan the ``systemd-run`` client —
    kill + await it, then re-raise CancelledError."""
    fake = _FakeSubprocess()

    async def fake_create_subprocess_exec(*argv, **kwargs):
        return fake

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)

    with pytest.raises(asyncio.CancelledError):
        await _default_run([SYSTEMD_RUN_BIN, "--user", "--", "/bin/true"])

    assert fake.killed is True
    assert fake.waited is True
    assert fake.reaped_order == ["kill", "wait"]
