"""ENSEMBLE-32: platform gate tests (boot + registration belt-and-braces)."""

import ast
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

from daemon.api import _boot_ram_guard
from daemon.config import RamGuardConfig
from daemon.services.ram_guard import get_ram_guard, set_ram_guard
from daemon.services.ram_guard.guard import RamGuard
from daemon.services.ram_guard.verdict import STATE_REFUSED
from daemon.services.ram_guard.platform.ladder import platform_supported
from tests.helpers.ram_guard_boot_sweep_overlay import isolate_boot_sweep


#: The boot-sweep overlay's interception record for THIS process.
#: HOST STATE, never a measurement constant — no assertion depends on it.
BOOT_SWEEP_INTERCEPTED: list = []


@pytest.fixture(autouse=True)
def _isolate_the_boot_sweep(monkeypatch):
    """TEST-ONLY: isolate the boot path's HOST interaction.

    The instrument is the SHARED, canonical-shaped helper
    (``tests/helpers/ram_guard_boot_sweep_overlay.py``): it patches
    ``linux_cgroup.run`` and intercepts ONLY
    ``["systemctl", "stop", <ensemble-exec-*>]``; ``list-units`` and
    ``reset-failed`` pass through; nothing else is touched.  See the helper's
    module docstring for the full shape and the no-assertion-disabled proof.

    Teardown: ``monkeypatch`` restores the original ``run``; the interception
    record is appended to the module list and printed (evidence only).
    """
    intercepted = isolate_boot_sweep(monkeypatch)
    print("BOOT_SWEEP_OVERLAY: active", flush=True)
    yield intercepted
    BOOT_SWEEP_INTERCEPTED.extend(intercepted)
    print(
        "BOOT_SWEEP_OVERLAY: intercepted %d systemctl stop call(s): %s"
        % (len(intercepted), intercepted),
        flush=True,
    )


@pytest.fixture
def _linux(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")


@pytest.fixture
def _darwin(monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")


def test_platform_supported_linux():
    assert platform_supported("linux") is True
    assert platform_supported("linux2") is True


def test_platform_supported_darwin():
    assert platform_supported("darwin") is False
    assert platform_supported("win32") is False


def test_boot_inert_on_darwin(_darwin, caplog):
    """_boot_ram_guard under darwin => None guard, None app.state, exactly one OFF line."""
    app = FastAPI()
    app.state.ram_guard = "sentinel"
    cfg = SimpleNamespace(
        ram_guard_derived_switch=True,
        ram_guard=RamGuardConfig(ceiling_mib=3072),
    )
    with caplog.at_level(logging.INFO):
        guard = _boot_ram_guard(app, manager=SimpleNamespace(), config=cfg)
    assert guard is None
    assert app.state.ram_guard is None
    off_lines = [r for r in caplog.records if "[RamGuard] OFF" in r.getMessage()]
    assert len(off_lines) == 1
    # ensure facade cleared
    assert get_ram_guard() is None
    set_ram_guard(None)


def test_boot_registers_on_linux(_linux):
    app = FastAPI()
    cfg = SimpleNamespace(
        ram_guard_derived_switch=True,
        ram_guard=RamGuardConfig(ceiling_mib=3072),
    )
    guard = _boot_ram_guard(app, manager=SimpleNamespace(), config=cfg)
    try:
        assert guard is not None
        assert app.state.ram_guard is guard
        assert get_ram_guard() is guard
    finally:
        if app.state.ram_guard is not None:
            app.state.ram_guard.stop()
            app.state.ram_guard.join(timeout=3.0)
        set_ram_guard(None)


def test_register_refuses_on_darwin_platform():
    """Belt-and-braces: a guard constructed on darwin refuses registration."""
    g = RamGuard(
        enabled=True,
        resolved_ceiling=(1024 * 1024, "test"),
        platform="darwin",
    )
    rec = g.register(
        tracking_id="t" * 32,
        instance_id="i-1",
        lane="bash",
        pid=1234,
        pgid=1234,
        start_time_jiffies=999,
    )
    assert rec is not None
    assert rec.state == STATE_REFUSED
    assert rec.reason == "refused:platform-unsupported"
    assert g.counters_snapshot()["ram_kill_refusals_p0"] == 1


def test_register_registers_on_linux_platform():
    g = RamGuard(
        enabled=True,
        resolved_ceiling=(1024 * 1024, "test"),
        platform="linux",
    )
    rec = g.register(
        tracking_id="t" * 32,
        instance_id="i-1",
        lane="bash",
        pid=1234,
        pgid=1234,
        start_time_jiffies=999,
    )
    assert rec is not None
    assert not (rec.state == STATE_REFUSED and rec.reason == "refused:platform-unsupported")
def test_register_absent_does_not_emit_leader_unreadable():
    g = RamGuard(enabled=True, resolved_ceiling=(1024 * 1024, "test"), platform="linux")
    rec = g.register(
        tracking_id="a" * 32, instance_id="i-1", lane="bash", pid=1234, pgid=1234,
        start_time_jiffies=None, start_time_status="absent",
    )
    assert rec is None
    assert g.counters_snapshot()["ram_kill_refusals_p5"] == 0


def test_register_unreadable_still_leader_unreadable():
    g = RamGuard(enabled=True, resolved_ceiling=(1024 * 1024, "test"), platform="linux")
    rec = g.register(
        tracking_id="b" * 32, instance_id="i-1", lane="bash", pid=1234, pgid=1234,
        start_time_jiffies=None, start_time_status="unreadable",
    )
    assert rec is not None
    assert rec.reason == "refused:leader-unreadable"
    assert g.counters_snapshot()["ram_kill_refusals_p5"] == 1


def test_register_platform_unavailable_never_leader_unreadable():
    g = RamGuard(enabled=True, resolved_ceiling=(1024 * 1024, "test"), platform="darwin")
    rec = g.register(
        tracking_id="c" * 32, instance_id="i-1", lane="bash", pid=1234, pgid=1234,
        start_time_jiffies=999, start_time_status="unsupported",
    )
    assert rec is not None
    assert rec.reason == "refused:platform-unsupported"
    assert rec.reason != "refused:leader-unreadable"
    assert g.counters_snapshot()["ram_kill_refusals_p0"] == 1
    assert g.counters_snapshot()["ram_kill_refusals_p5"] == 0

def test_classify_proc_stat_error_process_lookup_is_absent():
    from daemon.services.ram_guard.platform.linux_proc import classify_proc_stat_error
    assert classify_proc_stat_error(ProcessLookupError('gone')) == 'absent'
    assert classify_proc_stat_error(FileNotFoundError('gone')) == 'absent'
    assert classify_proc_stat_error(PermissionError('denied')) == 'unreadable'
    assert classify_proc_stat_error(OSError('other')) == 'unreadable'

def test_register_empty_tracking_id_returns_none():
    g = RamGuard(enabled=True, resolved_ceiling=(1024*1024, 'test'), platform='linux')
    rec = g.register(tracking_id='', instance_id='i-1', lane='bash', pid=1, pgid=1, start_time_jiffies=1)
    assert rec is None


# ═══════════════════════════════════════════════════════════════════════════
# The 2026-12-08 pins — the portability seam, the refusals, the fail-closed
# discriminators and the Dec-7 escape vector.
# ═══════════════════════════════════════════════════════════════════════════


PACKAGE_DIR = Path(__file__).resolve().parents[3] / "daemon" / "services" / "ram_guard"

#: The PORTABLE CORE — the modules that must reference NOTHING
#: platform-specific.  The seam (``platform`` / ``platform.base``) is the
#: interface the core talks to; an IMPLEMENTATION module is forbidden.
CORE_MODULES = (
    "ceiling.py",
    "budget.py",
    "spawn.py",
    "errors.py",
    "events.py",
    "reasons.py",
    "verdict.py",
    "snapshot.py",
    "publisher.py",
)
# NOTE: ``support.py`` is deliberately NOT in the core set — it is the
# ``/proc`` HELPER (``read_stat_entry`` / ``proc_start_time``), so it is
# platform-specific by construction.

#: The platform-SPECIFIC MECHANISMS the core may never reach for.
#:
#: These are the INVOCATION surfaces, not mere names: the core may
#: COMPARE a command's leading token with ``"systemd-run"`` (the
#: tripwire — a NAME compared against, and the tripwire is what stops
#: a command from minting its own scope), but it may never invoke a
#: unit manager, read ``/proc``, signal a process or group, or shell
#: out.
FORBIDDEN_TOKENS = (
    "os.killpg",
    "killpg",
    "/proc/",
    "import signal",
    "signal.SIG",
    "platform.system",
    "subprocess",
    "os.kill",
    "os.system",
    "popen",
)

#: The platform IMPLEMENTATION modules the core may never import.
FORBIDDEN_IMPORTS = (
    "platform.linux_cgroup",
    "platform.linux_proc",
    "platform.linux_tracked",
    "platform.footprint",
    "platform.ladder",
    # …nor any unit-manager / bus client (the invocation surface).
    "systemd",
    "dbus",
    "sdbus",
)
# DELIBERATELY NOT forbidden: ``platform.systemd_bus``.  It is a
# stdlib-only LEAF (no subprocess, no manager invocation) that the core
# would need only for pure decisions, and the invariant this gate really
# enforces is "the core never INVOKES a manager" (FORBIDDEN_TOKENS), not
# "the core never names a bus constant".  Today no core module imports it
# (grep-verified), so the question is hypothetical; adding it here would
# claim more than the architecture requires.


def _strip_docstrings(tree):
    """The tree without its docstrings (the CODE only)."""
    for node in ast.walk(tree):
        if isinstance(
            node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            body = list(node.body)
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]
    return tree


def test_the_portable_core_references_nothing_platform_specific():
    """The PORTABILITY pin — the core is portable BY CONSTRUCTION.

    A static/import inspection: the core modules name no
    platform-specific mechanism (no ``/proc``, no ``systemd``, no
    signals, no process groups, no subprocess) and import no platform
    IMPLEMENTATION — only the seam (``platform`` / ``platform.base``).
    """
    import ast

    for name in CORE_MODULES:
        path = PACKAGE_DIR / name
        assert path.exists(), name
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        # The CODE only — a docstring may NAME a forbidden mechanism
        # (the tripwire's own docstring names ``systemd-run``); what
        # matters is that the module never CALLS or READS one.
        code = ast.unparse(_strip_docstrings(tree))
        for token in FORBIDDEN_TOKENS:
            assert token not in code, f"{name} references {token!r}"
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("platform.linux"), (
                    f"{name} imports the platform implementation "
                    f"{node.module!r}"
                )
                assert node.module not in FORBIDDEN_IMPORTS, (
                    f"{name} imports the platform implementation "
                    f"{node.module!r}"
                )
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("platform.linux"), (
                        f"{name} imports the platform implementation "
                        f"{alias.name!r}"
                    )
                    assert alias.name not in FORBIDDEN_IMPORTS, (
                        f"{name} imports {alias.name!r}"
                    )


def test_the_core_imports_only_the_seam():
    """The core reaches the platform ONLY through the seam's interface."""
    import ast

    for name in CORE_MODULES:
        tree = ast.parse((PACKAGE_DIR / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("platform"):
                    assert node.module in ("platform", "platform.base"), (
                        f"{name} imports {node.module!r} — the seam's "
                        f"interface is platform / platform.base only"
                    )


# ── The Darwin / Windows refusals ──────────────────────────────────────────


@pytest.mark.parametrize(
    "system_name,enforcer_name",
    (("Darwin", "macos-rlimit"), ("Windows", "windows-jobobject")),
)
def test_an_unimplemented_platform_refuses_and_names_itself(
    system_name, enforcer_name, monkeypatch
):
    """The refusal NAMES the platform AND the missing enforcer.

    The platform is ABSENT from the registry ⇒ the execution is REFUSED
    (never silently downgraded) and the typed envelope carries the
    platform + the enforcer that is not implemented.
    """
    from daemon.services.ram_guard import platform as platform_module
    from daemon.services.ram_guard.platform import resolve_enforcer

    monkeypatch.setattr(platform_module, "platform_name", lambda: system_name)
    enforcer, capability = resolve_enforcer("require")
    assert enforcer is None
    assert capability.available is False
    assert system_name in capability.reason
    assert enforcer_name in capability.reason

    from daemon.services.ram_guard.spawn import prepare_spawn

    prepared = prepare_spawn(
        guard=_FakeGuard(),
        tracking_id="t-1",
        instance_id="i-1",
        lane="bash",
        command="echo hi",
    )
    assert prepared.admitted is False
    assert prepared.reason == "containment-unavailable"
    assert prepared.containment == "unavailable"
    assert system_name in prepared.capability_reason


def test_the_capability_renderer_is_live_and_reaches_the_refusal():
    """``describe_capability`` is LIVE — it is NOT dead code (2026-12-22).

    The carrier's verification-round commit message claimed "the stray
    duplicate ``describe_capability`` header is removed".  That claim was
    **FALSE**: the carrier removed the ALIAS cluster and merely DISPLACED
    the def.  The def is still CALLED — here, at the containment-
    unavailable refusal — and its rendering reaches the refusal envelope.
    This pin exists so a future dead-code sweep cannot repeat the
    carrier's error.
    """
    import importlib

    spawn = importlib.import_module("daemon.services.ram_guard.spawn")
    assert hasattr(spawn, "describe_capability")
    # It is a module-level def (importable directly), not part of the
    # curated ``__all__`` surface — that is fine: liveness is about the
    # CALL SITE, not the export list.
    assert callable(spawn.describe_capability)

    calls: list = []
    real = spawn.describe_capability

    def _counting(capability):
        calls.append(capability)
        return real(capability)

    from daemon.services.ram_guard.platform import base as platform_base

    capability = platform_base.Capability(
        available=False,
        reason="systemd-run-absent",
        detail="Linux",
    )
    assert real(capability) == "unavailable: systemd-run-absent (platform=Linux)"

    # The CALL SITE is the containment-unavailable refusal: drive
    # ``prepare_spawn`` with a guard whose enforcer is absent and read the
    # rendered capability off the refusal.
    class _NoEnforcerGuard:
        containment_mode = "require"

        def admit(self, **_kwargs):
            from daemon.services.ram_guard.guard import AdmissionOutcome

            return AdmissionOutcome(
                admitted=True,
                ceiling_bytes=256 * 1024 * 1024,
                ceiling_source="mem-available",
                budget={},
                reason=None,
                lane_key="daemon",
                mem_available_bytes=0,
            )

        def resolve_enforcer(self, _mode=None):
            return None, capability

    prepared = spawn.prepare_spawn(
        guard=_NoEnforcerGuard(),
        tracking_id="t-renderer-live",
        instance_id="i-1",
        lane="bash",
        command="echo hi",
    )
    assert prepared.admitted is False
    assert prepared.reason == "containment-unavailable"
    # The renderer produced this text — the def is on the LIVE path.
    assert prepared.capability_reason == real(capability)
    assert prepared.capability_reason == "unavailable: systemd-run-absent (platform=Linux)"


class _FakeGuard:
    """The minimal guard double for the admission + enforcer seam."""

    def __init__(self):
        from daemon.services.ram_guard.guard import AdmissionOutcome

        self.containment_mode = "require"
        self._outcome = AdmissionOutcome(
            admitted=True,
            ceiling_bytes=256 * 1024 * 1024,
            ceiling_source="mem-available",
            budget={},
            reason=None,
            lane_key="i-1",
            mem_available_bytes=0,
        )

    def admit(self, **kwargs):
        return self._outcome

    def resolve_enforcer(self, mode=None):
        from daemon.services.ram_guard.platform import resolve_enforcer

        return resolve_enforcer(mode or self.containment_mode)


def test_the_default_containment_mode_is_require():
    """The DEFAULT is fail-closed: ``require`` (never a silent downgrade)."""
    from daemon.config import RamGuardConfig
    from daemon.services.ram_guard.platform import MODE_REQUIRE

    assert RamGuardConfig().containment == MODE_REQUIRE
    assert MODE_REQUIRE == "require"


def test_a_missing_capability_refuses_before_the_spawn(monkeypatch):
    """The capability missing ⇒ the REFUSAL — the command never starts."""
    from daemon.services.ram_guard import platform as platform_module
    from daemon.services.ram_guard.spawn import prepare_spawn

    monkeypatch.setattr(platform_module, "platform_name", lambda: "Darwin")
    prepared = prepare_spawn(
        guard=_FakeGuard(),
        tracking_id="t-1",
        instance_id="i-1",
        lane="bash",
        command="echo hi",
    )
    assert prepared.admitted is False
    assert prepared.reason == "containment-unavailable"
    # NOTHING was armed — the containment says so.
    assert prepared.containment == "unavailable"
    assert prepared.enforcer is None


def test_the_tripwire_refuses_a_leading_systemd_run():
    """A leading ``systemd-run`` is REFUSED (``unit-spawn-refused``).

    The command would mint its OWN scope and leave the capped cgroup.
    """
    from daemon.services.ram_guard.spawn import prepare_spawn

    prepared = prepare_spawn(
        guard=_FakeGuard(),
        tracking_id="t-1",
        instance_id="i-1",
        lane="bash",
        command="systemd-run --scope sleep 10",
    )
    assert prepared.admitted is False
    assert prepared.reason == "unit-spawn-refused"
    assert prepared.containment == "unavailable"


def test_a_vanished_unit_is_an_unattributed_kill(monkeypatch):
    """The unit vanished before its Result could be read ⇒ UNATTRIBUTED.

    Never mapped to success: the cause is unprovable.
    """
    from daemon.services.ram_guard.platform import base as base_module
    from daemon.services.ram_guard.platform.linux_cgroup import (
        LinuxCgroupEnforcer,
        UnitOutcome,
    )

    enforcer = LinuxCgroupEnforcer()
    handle = base_module.ArmedExecution(
        kind="linux-cgroup",
        pid=4242,
        pgid=4242,
        unit="ensemble-exec-t-1.service",
        tracking_id="t-1",
        process=None,
    )
    monkeypatch.setattr(
        "daemon.services.ram_guard.platform.linux_cgroup.read_unit_outcome",
        lambda unit, cgroup_root=None, **kw: UnitOutcome(unit=unit, vanished=True),
    )
    verdict = enforcer.classify(handle, 137)
    assert verdict.kind == base_module.EXIT_UNATTRIBUTED
    assert "unattributed" in verdict.reason or "vanish" in verdict.reason


def test_a_proven_cgroup_oom_is_attributed():
    """``Result=oom-kill`` (or a proven ``oom_kill``) ⇒ the OOM verdict."""
    from daemon.services.ram_guard.platform.base import EXIT_ENFORCER_OOM
    from daemon.services.ram_guard.platform.linux_cgroup import UnitOutcome

    assert UnitOutcome(unit="u", result="oom-kill").proven_oom is True
    assert UnitOutcome(unit="u", oom_killed=True).proven_oom is True
    assert UnitOutcome(unit="u", result="success").proven_oom is False
    assert EXIT_ENFORCER_OOM == "enforcer-oom"


# ── The Dec-7 escape vector ────────────────────────────────────────────────


def test_the_dec7_union_enumerates_by_pgid_sid_stamp_and_closure(tmp_path):
    """The union is pgid ∪ sid ∪ ENV-STAMP ∪ the ppid closure.

    The Dec-7 shape: a member that LEFT the tracked process group is
    still OWNED (the stamp) and a grandchild is still owned (the
    closure) — the union is what the kill must reach.
    """
    from daemon.services.ram_guard.platform.linux_proc import (
        scan_env_stamp_index,
        scan_proc,
    )
    from daemon.services.ram_guard.platform.linux_tracked import (
        LinuxTrackedEnforcer,
    )
    from daemon.services.ram_guard.platform.base import ArmedExecution
    from tests.unit.services.ram_guard_fixtures import (
        FakeProc,
        write_proc_tree,
    )

    root = tmp_path / "proc"
    write_proc_tree(
        root,
        [
            # The leader (pgid 4242, sid 4242).
            FakeProc(pid=4242, pgrp=4242, ppid=1, starttime=4242, rss_kb=1024,
                     pss_kb=512,
                     environ=b"PATH=/bin\x00ENSEMBLE_BASH_TRACKING_ID=t-1\x00"),
            # The member that LEFT the group — the stamp still owns it.
            FakeProc(pid=5252, pgrp=5252, ppid=1, starttime=4243, rss_kb=1024,
                     pss_kb=512,
                     environ=b"PATH=/bin\x00ENSEMBLE_BASH_TRACKING_ID=t-1\x00"),
            # The grandchild (the ppid closure).
            FakeProc(pid=4342, pgrp=4242, ppid=4242, starttime=4244, rss_kb=1024,
                     pss_kb=512,
                     environ=b"PATH=/bin\x00ENSEMBLE_BASH_TRACKING_ID=t-1\x00"),
        ],
    )
    enforcer = LinuxTrackedEnforcer(proc_root=root)
    handle = ArmedExecution(
        kind="linux-tracked",
        pid=4242,
        pgid=4242,
        tracking_id="t-1",
        process=None,
        metadata={"lane": "bash", "instance_id": "i-1"},
    )
    table = scan_proc(root)
    stamp_index = scan_env_stamp_index(
        root,
        markers={"t-1": "ENSEMBLE_BASH_TRACKING_ID"},
    )
    union = enforcer._union(handle, table, stamp_index)
    assert 4242 in union, "the pgid member"
    assert 4342 in union, "the closure member"
    assert 5252 in union, "the member that left the group (the env stamp)"


def test_the_dec7_kill_is_per_pid_and_killed_only_when_the_union_is_empty(
    tmp_path, monkeypatch
):
    """The kill reaches EVERY union member; the verdict is KILLED only
    when the union is PROVABLY empty.

    The control: a member that survives the kill ⇒ ``kill-failed`` (the
    survivors are still the daemon's problem).
    """
    from daemon.services.ram_guard.platform.ladder import ram_kill_ladder
    from daemon.services.ram_guard.platform.linux_proc import scan_proc
    from tests.unit.services.ram_guard_fixtures import (
        FakeProc,
        install_kill_census,
        kill_tree,
        write_proc_tree,
    )

    root = tmp_path / "proc"
    write_proc_tree(
        root,
        [
            FakeProc(pid=4242, pgrp=4242, ppid=1, starttime=4242, rss_kb=1024,
                     pss_kb=512,
                     environ=b"PATH=/bin\x00ENSEMBLE_BASH_TRACKING_ID=t-1\x00"),
            # The member that LEFT the group — the union's hard case.
            FakeProc(pid=5252, pgrp=5252, ppid=1, starttime=4243, rss_kb=1024,
                     pss_kb=512,
                     environ=b"PATH=/bin\x00ENSEMBLE_BASH_TRACKING_ID=t-1\x00"),
        ],
    )
    census = install_kill_census(monkeypatch, tmp_path)
    union = (4242, 5252)
    status, reason = ram_kill_ladder(
        4242,
        4242,
        0.01,
        proc_root=root,
        tracking_id="t-1",
        captured_pgid=4242,
        registered=True,
        guard_enabled=True,
        platform="linux",
        lane="bash",
        watched_pids=union,
        union_pids=union,
    )
    assert status == "killed", reason
    # The PER-PID leg reached the member that left the group — the leg
    # the pgid-scoped signal alone could NOT deliver.
    assert (5252, 15) in census.per_pid, census.per_pid
    # The union is provably empty now.
    table = scan_proc(root)
    assert not [pid for pid in union if pid in table.entries]


def test_the_dec7_cgroup_kill_targets_the_unit_not_the_client():
    """Under ``linux-cgroup`` the kill targets the UNIT.

    A client-only kill (the ``--wait`` process) would leave the payload
    running inside the capped cgroup — the Dec-7 shape.  The kill is
    issued against the UNIT's name.
    """
    from daemon.services.ram_guard.platform.linux_cgroup import kill_unit

    calls = []

    def _fake_runner(argv, timeout=None):
        calls.append(list(argv))

        class _Completed:
            returncode = 0
            stdout = ""
            stderr = ""

        return _Completed()

    assert kill_unit("ensemble-exec-t-1.service", signal="KILL", runner=_fake_runner)
    assert calls, "the kill must be issued"
    argv = calls[0]
    assert "ensemble-exec-t-1.service" in argv, argv
    # It is a ``systemctl kill`` against the UNIT — never a signal to
    # the client pid.
    assert "kill" in argv, argv
    assert not any(str(token).isdigit() for token in argv[1:]), argv


def test_the_cgroup_unit_is_created_with_the_reservation_and_no_ids_on_the_default_bus(tmp_path):
    """The unit carries ``MemoryMax=<reservation>``; NO ids on the DEFAULT bus.

    **User-bus default (2026-12-19):** ``build_service_argv`` defaults to
    ``bus="user"``: the argv carries ``--user`` and NO ``--uid``/``--gid``
    (the user manager already runs as this uid and REFUSES identity
    switching — 216/GROUP).  The LEGACY system-bus shape keeps the pinned
    ids (a system transient runs payloads as ROOT otherwise).  Both close
    the swap escape (``MemorySwapMax=0``).
    """
    from daemon.services.ram_guard.platform.linux_cgroup import (
        build_service_argv,
        build_unit_name,
    )

    env = {"PATH": "/usr/bin:/bin", "HOME": "/home/nea", "LANG": "C.UTF-8",
           "TMPDIR": "/tmp", "OPENAI_API_KEY": "sk-not-a-real-key",
           "SYSTEM_ENCRYPTION_KEY": "not-a-real-key"}

    # User-bus default.
    argv = build_service_argv(
        tracking_id="t-1",
        argv=["/bin/true"],
        memory_max_bytes=64 * 1024 * 1024,
        swap_max_bytes=0,
        env=env,
        tracking_env_var="ENSEMBLE_BASH_TRACKING_ID",
    )
    joined = " ".join(argv)
    assert build_unit_name("t-1") in joined
    assert "--user" in argv[: argv.index("--")], argv
    assert "--uid=" not in joined and "--gid=" not in joined, argv
    assert "MemoryMax=67108864" in joined
    assert "MemorySwapMax=0" in joined
    assert "OOMPolicy=stop" in joined
    assert "KillMode=control-group" in joined

    # Legacy system-bus shape (explicit opt-in): ids pinned.
    legacy = " ".join(
        build_service_argv(
            tracking_id="t-1",
            argv=["/bin/true"],
            memory_max_bytes=64 * 1024 * 1024,
            swap_max_bytes=0,
            env=env,
            bus="system",
        )
    )
    assert "--user" not in legacy
    assert "--uid=" in legacy and "--gid=" in legacy
    # The environment is an ALLOW-LIST: only the four non-secret names
    # and the guard's own stamp travel.  The daemon's CREDENTIALS never
    # reach the unit's world-readable ``Environment=`` property.
    assert "--setenv=PATH=/usr/bin:/bin" in joined
    assert "--setenv=HOME=/home/nea" in joined
    assert "--setenv=LANG=C.UTF-8" in joined
    assert "--setenv=TMPDIR=/tmp" in joined
    assert "--setenv=ENSEMBLE_BASH_TRACKING_ID=t-1" in joined
    assert "OPENAI_API_KEY" not in joined
    assert "SYSTEM_ENCRYPTION_KEY" not in joined


def test_the_guard_never_echoes_a_forwarded_variable_value(caplog):
    """The SIBLING SURFACE: the guard's own output carries NO value.

    The forwarded environment is metadata-free by construction (the
    allow-list holds six non-secret names), and the guard's OWN log
    lines and the ENVELOPE must never echo a forwarded value — a
    forwarding bug that logs what it forwards is the same leak with a
    receipt attached.
    """
    import json
    import logging

    from daemon.services.ram_guard.errors import format_ram_envelope
    from daemon.services.ram_guard.guard import RamGuard
    from daemon.services.ram_guard.platform.linux_cgroup import forward_env

    sentinel = "sentinel-value-must-never-be-echoed-4f2c"
    forwarded = forward_env(
        {
            "PATH": "/usr/bin:/bin",
            "HOME": "/home/nea",
            "LANG": "C.UTF-8",
            "TMPDIR": "/tmp",
            "OPENAI_API_KEY": sentinel,
            "SYSTEM_ENCRYPTION_KEY": sentinel,
        },
        tracking_env_var="ENSEMBLE_BASH_TRACKING_ID",
        tracking_id="t-1",
    )
    # 1 — the allow-list: the secret never leaves the daemon.
    assert sentinel not in json.dumps(forwarded)
    assert "OPENAI_API_KEY" not in forwarded
    assert "SYSTEM_ENCRYPTION_KEY" not in forwarded
    assert set(forwarded) == {
        "PATH",
        "HOME",
        "LANG",
        "TMPDIR",
        "ENSEMBLE_BASH_TRACKING_ID",
    }

    # 2 — the guard's SPAWN log line carries no env VALUE.
    guard = RamGuard(enabled=True, resolved_ceiling=(1024 * 1024, "test"))
    record = guard.register(
        tracking_id="t-1",
        instance_id="i-1",
        lane="bash",
        pid=4242,
        pgid=4242,
        start_time_jiffies=4242,
    )
    assert record is not None
    with caplog.at_level(logging.INFO):
        guard._log_spawn(record)
    assert caplog.records, "the spawn line must be published"
    assert sentinel not in caplog.text
    assert sentinel not in format_ram_envelope(record)


def test_the_fence_host_pair_reaches_the_contained_child_and_the_allowlist_stays_closed():
    """THE FENCE PAIR travels; the ALLOW-LIST does NOT widen.

    The disk-sweep fence's host key (``DISK_SWEEP_FENCE_HOST``) and its
    host-facts PATH (``DISK_SWEEP_FENCE_HOST_FACTS``) live in the
    daemon's environment.  The CONTAINED (systemd-run) child used to
    receive NEITHER: the unit's ``Environment=`` property is built from
    ``FORWARDED_ENV_NAMES`` alone, so a fence running inside the unit
    fell back to ``hostname -s`` and resolved the WRONG host.

    The pair is ATOMIC — the host key without the facts file resolves
    the right key against the wrong facts (every candidate refused), and
    the facts file without the key falls back to ``hostname -s``.  Both
    names are NON-SECRET under the shared env-key policy (neither
    upper-cased name contains KEY / TOKEN / SECRET / PASSWORD /
    CREDENTIAL / PRIVATE / PWD / AUTH), so the world-readable property
    carries nothing secret — and every OTHER name stays dropped, so the
    allow-list remains CLOSED.
    """
    import json

    from daemon.services.ram_guard.platform.linux_cgroup import (
        FORWARDED_ENV_NAMES,
        forward_env,
    )

    # 1 — both fence names are ON the allow-list.
    assert "DISK_SWEEP_FENCE_HOST" in FORWARDED_ENV_NAMES
    assert "DISK_SWEEP_FENCE_HOST_FACTS" in FORWARDED_ENV_NAMES

    sentinel = "sentinel-secret-must-not-travel-7c31"
    forwarded = forward_env(
        {
            "PATH": "/usr/bin:/bin",
            "HOME": "/home/nea",
            "LANG": "C.UTF-8",
            "TMPDIR": "/tmp",
            "DISK_SWEEP_FENCE_HOST": "nea",
            "DISK_SWEEP_FENCE_HOST_FACTS": "/srv/ensemble/disk_sweep_host_facts",
            # names that are NOT on the allow-list — they must NOT travel.
            "OPENAI_API_KEY": sentinel,
            "SYSTEM_ENCRYPTION_KEY": sentinel,
        },
        tracking_env_var="ENSEMBLE_BASH_TRACKING_ID",
        tracking_id="t-1",
    )

    # 2 — the forwarded set is EXACTLY the seven names.
    assert set(forwarded) == {
        "DISK_SWEEP_FENCE_HOST",
        "DISK_SWEEP_FENCE_HOST_FACTS",
        "ENSEMBLE_BASH_TRACKING_ID",
        "HOME",
        "LANG",
        "PATH",
        "TMPDIR",
    }

    # 3 — the fence pair's VALUES travel, and the off-list names are DROPPED.
    assert forwarded["DISK_SWEEP_FENCE_HOST"] == "nea"
    assert (
        forwarded["DISK_SWEEP_FENCE_HOST_FACTS"]
        == "/srv/ensemble/disk_sweep_host_facts"
    )
    assert "OPENAI_API_KEY" not in forwarded
    assert "SYSTEM_ENCRYPTION_KEY" not in forwarded
    assert sentinel not in json.dumps(forwarded)

    # 4 — the ``extra`` lane honours the SAME allow-list: an off-list
    # name stays dropped, an on-list fence name now travels.
    extra_forwarded = forward_env(
        {"PATH": "/bin"},
        extra={
            "DISK_SWEEP_FENCE_HOST": "nea",
            "DISK_SWEEP_FENCE_HOST_FACTS": "/srv/ensemble/disk_sweep_host_facts",
            "OPENAI_API_KEY": sentinel,
        },
        tracking_env_var="ENSEMBLE_BASH_TRACKING_ID",
        tracking_id="t-1",
    )
    assert set(extra_forwarded) == {
        "DISK_SWEEP_FENCE_HOST",
        "DISK_SWEEP_FENCE_HOST_FACTS",
        "ENSEMBLE_BASH_TRACKING_ID",
        "PATH",
    }
    assert "OPENAI_API_KEY" not in extra_forwarded
    assert sentinel not in json.dumps(extra_forwarded)


def test_the_state_read_then_the_path_read_resolves_the_same_cgroup(
    tmp_path, monkeypatch
):
    """T-B1 REGRESSION — the ONE read serves BOTH consumers.

    RED against the partial-cache defect: a unit read through
    ``unit_state()`` and then read again through ``_cgroup_dir_for``
    within the TTL must NOT report "not alive" spuriously — the cgroup
    path must still resolve — and it must cost ONE fork.
    """
    from daemon.services.ram_guard.platform import linux_cgroup
    from daemon.services.ram_guard.platform.base import ArmedExecution

    cgroup_root = tmp_path / "cgroup"
    unit_dir = cgroup_root / "system.slice" / "ensemble-exec-t-1.service"
    unit_dir.mkdir(parents=True)
    calls = []

    class _Completed:
        stdout = "ControlGroup=/system.slice/ensemble-exec-t-1.service\n"
        stderr = ""
        returncode = 0

    def fake_run(argv, timeout=None):
        calls.append(list(argv))
        return _Completed()

    monkeypatch.setattr(linux_cgroup, "run", fake_run)
    enforcer = linux_cgroup.LinuxCgroupEnforcer(
        cgroup_root=cgroup_root, cgroup_cache_ttl_seconds=60.0
    )
    handle = ArmedExecution(
        kind="linux-cgroup",
        pid=4242,
        pgid=4242,
        unit="ensemble-exec-t-1.service",
        tracking_id="t-1",
        process=None,
        metadata={},
    )
    state = enforcer.unit_state(handle)
    assert state is not None, state
    assert state.control_group == "/system.slice/ensemble-exec-t-1.service"
    # the SECOND consumer — the path — must STILL resolve (the defect made
    # it answer "the cgroup path is UNKNOWN" ⇒ "not alive")
    assert enforcer.unit_alive(handle) is True
    # ONE fork for both consumers (the read is shared through the cache)
    assert len(calls) == 1, calls
