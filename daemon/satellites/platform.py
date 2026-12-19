"""Platform seam for the satellite ensure (D9) — minimal, no adapter class.

One module, two answers (mirrors ``daemon/services/ram_guard/platform/``):
accounting is platform-neutral; the OS-specific detachment (a transient
systemd unit on Linux) sits behind this seam.

* ``linux``  ⇒ armed (the USER-bus transient unit, plan §15b).
* ``darwin`` ⇒ NOT armed in this change — the platform is documented-only
  (``arm_supported`` False): a macOS kingdom-node SKIPS the whole ensure
  (logged, fail-closed). Detached double-fork + ``os.setsid`` is named in the
  deferred design (``docs/deployment.md``) and is not implemented here.
* ``win32``  ⇒ unsupported (False).

The detachment itself is :func:`start_detached`, which delegates to the
USER-bus transient start (``start_unit.systemd_run_user``) — the plan's
``start_detached`` seam. The import is LAZY (inside the function): the start
module imports nothing from here, but a module-level cycle would still be a
fragile shape for a seam module.
"""

from __future__ import annotations

import sys
from typing import Any, Optional

#: ``sys.platform`` as seen at import time.
PLATFORM_NAME: str = sys.platform

#: The only platform that arms the ensure in this change.
ARMED_PLATFORM = "linux"


def arm_supported(platform: str = sys.platform) -> bool:
    """True iff the satellite ensure may arm on ``platform``.

    Only Linux arms today (D9): the detach mechanism is the USER-bus transient
    unit. macOS is documented-only (skip, fail-closed); Windows is unsupported.
    """
    return str(platform).startswith(ARMED_PLATFORM)


async def start_detached(plan: Any, *, run_fn: Optional[Any] = None) -> Any:
    """Start the detached satellite process for ``plan`` (D9 seam).

    Delegates to :func:`daemon.satellites.start_unit.systemd_run_user` — the
    USER-bus transient unit is the only detach mechanism that actually leaves
    the main's cgroup on Linux. ``run_fn`` is forwarded so tests can inject a
    fake runner (no real ``systemd-run``); the return value is the
    ``start_unit.StartCall``.
    """
    from daemon.satellites import start_unit as SU

    return await SU.systemd_run_user(plan, run_fn=run_fn)


__all__ = ["ARMED_PLATFORM", "PLATFORM_NAME", "arm_supported", "start_detached"]
