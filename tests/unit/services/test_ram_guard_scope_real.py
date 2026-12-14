# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""The OPT-IN real-scope test — the tool-level RAM guard's REAL containment.

**OPT-IN.**  The whole module is skipped unless
``ENSEMBLE_RAM_GUARD_REAL_SCOPE=1`` is set in the environment: it
creates a REAL transient systemd unit with a REAL ``MemoryMax`` and
runs a REAL (≤ 64 MiB) memory hog inside it.  The house rule is that
the pack runs ONCE, in a quiet window, on the tester's schedule — never
in the ordinary gate.

**The shape (the rails).**

* the hog allocates **≤ 64 MiB** — never the OOM shape (the Dec-7
  incident's reproduction is NOT this test);
* the hog runs **INSIDE the capped unit** (``MemoryMax=64M``) — the
  kernel's cap is what stops it, not the guard's sampling;
* the test's own ``timeout 20`` bounds the payload;
* the test **SKIPS CLEANLY** when the capability is absent (no
  ``systemd-run``, no system bus, no authorization) — a skip is never a
  failure, and the skip reason is printed.

**What it proves.**  The kernel's verdict is READABLE and ATTRIBUTED:
the unit's own ``Result``/``memory.events`` says the payload was
OOM-killed, so the exit is never misreported as a success and never
silently attributed to the guard's own ladder.
"""

from __future__ import annotations

import asyncio
import dataclasses
import os
import subprocess
import sys
from pathlib import Path

import pytest

#: The opt-in switch.
REAL_SCOPE_ENV = "ENSEMBLE_RAM_GUARD_REAL_SCOPE"

# ── R7 — the CONTAINMENT SHAPE is a MEASUREMENT (the fleet-reservation lane) ──

#: The R7 payload's own bound — a bounded sleep, no privilege, no network,
#: no filesystem writes outside the unit.
R7_PAYLOAD_SECONDS = 5

#: The R7 execution's tracking id — the unit name is built from IT, so the
#: cleanup can only ever touch THIS unit.
R7_TRACKING_ID = "t-r7-containment-shape"

#: The cgroup root this host mounts (the enforcer's own default).
R7_CGROUP_ROOT = Path("/sys/fs/cgroup")


def _systemctl_show(unit: str, *props: str) -> dict:
    """READ-ONLY ``systemctl show`` — the unit's OWN properties.

    Never mutating (``show`` only), never touching another unit, and the
    values are used for ASSERTIONS only — nothing here is printed.
    """
    argv = ["systemctl", "show", str(unit)]
    for prop in props:
        argv.extend(["-p", prop])
    completed = subprocess.run(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=20,
        check=False,
    )
    values: dict = {}
    for line in completed.stdout.decode("utf-8", "replace").splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


@pytest.mark.asyncio
async def test_the_armed_payload_runs_in_the_units_cgroup(tmp_path):
    """R7 — the payload really runs INSIDE the unit's cgroup.

    **A reading of the spawn code can be wrong; a cgroup listing cannot.**
    This leg drives the guard's OWN arm path (``LinuxCgroupEnforcer.arm``)
    — the SAME method the tool lanes call — and then MEASURES:

    * the unit's ``ControlGroup`` (READ from the unit, never derived);
    * the unit's ``MainPID`` — the PAYLOAD's pid, which is NOT the
      ``systemd-run --wait`` client's pid (the payload is a child of
      systemd, in its own cgroup — ``linux_cgroup.py:25-38``);
    * that pid's membership in the unit's ``cgroup.procs`` AND in the
      kernel's own ``/proc/<pid>/cgroup``;
    * the argv SHAPE (``--unit=`` present, ``--scope`` absent);
    * that the ownership stamp reached the payload's environment (the
      R6 route-(i) precondition), matched EXACTLY and never printed;
    * that after the exit the pid is gone and the cgroup directory is
      gone.

    The cleanup touches ONLY this leg's own unit (its name is built from
    ``R7_TRACKING_ID``).
    """
    from daemon.services.ram_guard.platform.linux_cgroup import (
        LinuxCgroupEnforcer,
        build_unit_name,
        probe_capability,
    )

    capability = probe_capability()
    if not capability.available:
        pytest.skip(
            "the containment capability is absent (%s) — the R7 containment "
            "leg is skipped, NOT failed" % capability.reason
        )

    enforcer = LinuxCgroupEnforcer()
    request = dataclasses.replace(
        _request(
            argv=["/bin/sh", "-c", "sleep %d" % R7_PAYLOAD_SECONDS],
            cwd=str(tmp_path),
        ),
        tracking_id=R7_TRACKING_ID,
    )
    handle = await enforcer.arm(request, MEMORY_MAX_BYTES)
    unit = handle.unit
    try:
        assert unit, "the execution must be contained in a unit"
        # The unit is named from THIS leg's tracking id ⇒ the cleanup can
        # only ever reach this unit.
        assert unit == build_unit_name(R7_TRACKING_ID), unit

        # ── the payload's pid (the unit's MainPID — NOT the client) ──
        main_pid = 0
        for _ in range(100):
            main_pid = int(_systemctl_show(unit, "MainPID").get("MainPID", "0") or 0)
            if main_pid:
                break
            await asyncio.sleep(0.1)
        assert main_pid, "the unit never reported a MainPID"

        # ── the unit's OWN cgroup path (READ, never derived) ──
        control_group = _systemctl_show(unit, "ControlGroup").get("ControlGroup", "")
        assert control_group and control_group != "/", (
            "the unit must report a ControlGroup: %r" % control_group
        )
        cgroup_dir = R7_CGROUP_ROOT / control_group.lstrip("/")
        assert cgroup_dir.is_dir(), cgroup_dir

        # ── the MEASUREMENT: the payload's pid is IN the unit's cgroup ──
        procs = (cgroup_dir / "cgroup.procs").read_text().split()
        assert str(main_pid) in procs, (
            "the payload pid is not in the unit's cgroup.procs (%s)" % sorted(procs)
        )
        kernel_cgroup = Path("/proc/%d/cgroup" % main_pid).read_text()
        assert control_group in kernel_cgroup, kernel_cgroup

        # ── the argv SHAPE (measured from the CLIENT's own cmdline) ──
        # The unit's ``ExecStart`` is the PAYLOAD's command (systemd-run is
        # the CLIENT, not the unit's ExecStart) ⇒ the shape is measured
        # where it is actually built: the client's own /proc cmdline.
        client_argv = Path("/proc/%d/cmdline" % handle.pid).read_bytes().split(b"\x00")
        client_text = b" ".join(client_argv).decode("utf-8", "replace")
        assert "--unit=" + unit in client_text, client_text
        assert "--scope" not in client_text, client_text
        assert "--property=MemoryMax=" in client_text, client_text

        # ── the ownership stamp reached the payload (R6 route (i)'s input) ──
        environ = Path("/proc/%d/environ" % main_pid).read_bytes()
        assert b"ENSEMBLE_BASH_TRACKING_ID=" + R7_TRACKING_ID.encode() in (
            environ.split(b"\x00")
        ), "the ownership stamp did not reach the payload's environment"

        # ── after the exit: the pid is gone and the cgroup is gone ──
        await asyncio.wait_for(
            handle.process.wait(), timeout=R7_PAYLOAD_SECONDS + 20
        )
        for _ in range(50):
            if not (cgroup_dir / "cgroup.procs").exists():
                break
            await asyncio.sleep(0.1)
        assert not Path("/proc/%d" % main_pid).exists(), "the payload survived"
        assert not cgroup_dir.exists(), "the unit's cgroup survived the exit"
    finally:
        try:
            enforcer.release(handle)
        except Exception:  # noqa: BLE001 — the cleanup never breaks the leg
            pass


#: The unit's cap — 64 MiB (the hog's ceiling).
MEMORY_MAX_BYTES = 64 * 1024 * 1024

#: The hog's allocation — 64 MiB (never more).
HOG_BYTES = 64 * 1024 * 1024

#: The payload's own bound.
PAYLOAD_TIMEOUT_SECONDS = 20


pytestmark = pytest.mark.skipif(
    os.environ.get(REAL_SCOPE_ENV) != "1",
    reason=(
        "opt-in: set %s=1 to run the REAL containment scope (it mints a "
        "transient unit with a MemoryMax and runs a real memory hog)"
        % REAL_SCOPE_ENV
    ),
)


def _hog_script(tmp_path: Path) -> Path:
    """The hog — allocates exactly 64 MiB and then holds it."""
    script = tmp_path / "hog.py"
    script.write_text(
        "import time\n"
        "buf = bytearray(%d)\n"
        "for off in range(0, len(buf), 4096):\n"
        "    buf[off] = 1\n"
        "time.sleep(%d)\n"
        "print('survived')\n" % (HOG_BYTES, PAYLOAD_TIMEOUT_SECONDS),
        encoding="utf-8",
    )
    return script


def test_the_cgroup_capability_is_present_or_the_test_skips_cleanly(caplog):
    """The capability probe — a skip, never a failure."""
    from daemon.services.ram_guard.platform.linux_cgroup import probe_capability

    capability = probe_capability()
    if not capability.available:
        pytest.skip(
            "the containment capability is absent (%s) — the real-scope "
            "leg is skipped, NOT failed" % capability.reason
        )
    assert capability.available is True


@pytest.mark.asyncio
async def test_the_kernel_cap_stops_the_hog_and_the_verdict_is_attributed(
    tmp_path, caplog
):
    """The REAL containment: the kernel's cap stops the hog.

    The payload allocates 64 MiB inside a unit capped at 64 MiB ⇒ the
    kernel OOM-kills it ⇒ the unit's OWN state (``Result=oom-kill``)
    is the proof ⇒ the verdict is the ENFORCER's OOM, never a success
    and never the guard's own ladder.
    """
    from daemon.services.ram_guard.platform.base import EXIT_ENFORCER_OOM
    from daemon.services.ram_guard.platform.linux_cgroup import (
        LinuxCgroupEnforcer,
        probe_capability,
    )

    capability = probe_capability()
    if not capability.available:
        pytest.skip(
            "the containment capability is absent (%s) — the real-scope "
            "leg is skipped, NOT failed" % capability.reason
        )

    script = _hog_script(tmp_path)
    enforcer = LinuxCgroupEnforcer()
    request = _request(
        argv=[
            "/usr/bin/timeout",
            str(PAYLOAD_TIMEOUT_SECONDS),
            sys.executable,
            str(script),
        ],
        cwd=str(tmp_path),
    )
    handle = await enforcer.arm(request, MEMORY_MAX_BYTES)
    try:
        assert handle.unit, "the execution must be contained in a unit"
        returncode = await asyncio.wait_for(
            handle.process.wait(), timeout=PAYLOAD_TIMEOUT_SECONDS + 20
        )
        verdict = enforcer.classify(handle, returncode)
        # The verdict is ATTRIBUTED: the kernel stopped the payload at
        # its cap.  It is never mapped to "ok".
        assert verdict.kind == EXIT_ENFORCER_OOM, verdict
        assert verdict.reason, "the verdict must carry its reason"
        assert "oom" in verdict.reason.lower(), verdict.reason
    finally:
        try:
            enforcer.release(handle)
        except Exception:  # noqa: BLE001 — the cleanup never breaks the leg
            pass


def _request(*, argv, cwd):
    """The enforcer's request — the command, its cwd and a MINIMAL env.

    The environment is the ALLOW-LIST subset only: the request never
    carries the daemon's environment (the unit's ``Environment=``
    property is world-readable).
    """
    from daemon.services.ram_guard.platform.base import MemoryRequest

    return MemoryRequest(
        argv=list(argv),
        cwd=cwd,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
             "HOME": os.environ.get("HOME", "/tmp"),
             "LANG": os.environ.get("LANG", "C.UTF-8"),
             "TMPDIR": os.environ.get("TMPDIR", "/tmp")},
        stdin=None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        shell=False,
        tracking_id="t-real-scope",
        lane="bash",
        instance_id="i-real-scope",
    )
