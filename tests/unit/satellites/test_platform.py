"""Unit tests for the platform seam (D9): the arming matrix and the
``start_detached`` delegation to the USER-bus transient start.

No real ``systemd-run``: the delegation is exercised with an injected fake
runner through ``start_unit.systemd_run_user``.
"""

from __future__ import annotations

import pytest

from daemon.satellites import platform as P
from daemon.satellites.start_unit import ArgvPlan, SYSTEMD_RUN_BIN


# ── arm_supported matrix ─────────────────────────────────────────────────
@pytest.mark.parametrize("value", ["linux", "linux2", "linux5.15"])
def test_arm_supported_linux(value):
    assert P.arm_supported(value) is True


@pytest.mark.parametrize("value", ["darwin", "win32", "freebsd13", ""])
def test_arm_supported_non_linux(value):
    assert P.arm_supported(value) is False


def test_arm_supported_default_reads_sys_platform():
    # The default argument is the import-time sys.platform — same module value.
    assert P.arm_supported() is P.arm_supported(P.PLATFORM_NAME)
    assert P.ARMED_PLATFORM == "linux"


def test_all_exports():
    assert set(P.__all__) == {"ARMED_PLATFORM", "PLATFORM_NAME", "arm_supported", "start_detached"}


# ── start_detached delegation ────────────────────────────────────────────
async def test_start_detached_delegates_to_the_user_bus_start():
    plan = ArgvPlan(
        argv=[SYSTEMD_RUN_BIN, "--user", "--unit=ensemble-satellite-views@x.service", "--", "/bin/true"],
        disclosure={"unit_name": "ensemble-satellite-views@x.service"},
    )
    seen: dict = {}

    async def fake_run(argv, env):
        seen["argv"] = list(argv)
        seen["env"] = dict(env or {})
        return 0, "", ""

    result = await P.start_detached(plan, run_fn=fake_run)
    assert result.ok is True
    assert result.refused_reason is None
    assert seen["argv"] == plan.argv
    # The bus env is the explicit one (XDG_RUNTIME_DIR + DBUS_SESSION_BUS_ADDRESS).
    assert "XDG_RUNTIME_DIR" in seen["env"]
    assert "DBUS_SESSION_BUS_ADDRESS" in seen["env"]


async def test_start_detached_propagates_a_refusal():
    plan = ArgvPlan(
        argv=[SYSTEMD_RUN_BIN, "--user", "--unit=ensemble-satellite-views@x.service", "--", "/bin/true"],
        disclosure={"unit_name": "ensemble-satellite-views@x.service"},
    )

    async def denied_run(argv, env):
        return 1, "", "Failed to start transient service unit: Access denied"

    result = await P.start_detached(plan, run_fn=denied_run)
    assert result.ok is False
    assert result.refused_reason == "polkit-denied"
