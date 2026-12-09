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
import os
import subprocess
import sys
from pathlib import Path

import pytest

#: The opt-in switch.
REAL_SCOPE_ENV = "ENSEMBLE_RAM_GUARD_REAL_SCOPE"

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
