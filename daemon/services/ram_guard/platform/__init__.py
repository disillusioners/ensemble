"""``platform`` — the PORTABILITY SEAM (the registry).

Contract: the 2026-12-08 tool-level fix, addendum 2 (the Emperor's
standing portability constraint).

**The registry's whole job** is to answer two questions for the
platform the daemon is running on:

1. *How much memory is available?* → a :class:`MemoryInfo`.
2. *Which mechanism enforces the ceiling?* → a :class:`MemoryEnforcer`
   (or ``None`` — and ``None`` means the execution is REFUSED, never
   downgraded to a weaker path).

**The registered enforcers today.**

============  ==========================================================
platform      enforcer
============  ==========================================================
Linux         ``linux-cgroup`` (the transient unit + ``MemoryMax``) —
              the primary; ``linux-tracked`` (the sampling lane) — the
              fallback and the always-on second line.
Darwin        **ABSENT** — ``macos-rlimit`` is NAMED but NOT
              implemented.  The refusal says so.
Windows       **ABSENT** — ``windows-jobobject`` is NAMED but NOT
              implemented.  The refusal says so.
============  ==========================================================

**The fail-closed rule (addendum 2 P2).**  ``RAM_GUARD_CONTAINMENT``
DEFAULTS TO ``require``: when no enforcer can be armed — an unsupported
platform, a missing privilege, a D-Bus that is down, an authorization
that was denied — the execution is REFUSED with the typed envelope
naming the missing capability.  It is NEVER silently downgraded to a
weaker path.

``auto`` (the cgroup first, the STATED tracked fallback with an ERROR
event) and ``tracked`` (the sampling lane always) remain EXPLICIT
operator opt-ins.

**The refusal text names the platform AND the missing enforcer**, e.g.
``containment-unavailable: no memory enforcer for Darwin (macos-rlimit
not implemented)`` — so an operator knows exactly what is missing.
"""

from __future__ import annotations

import logging
import platform as _platform_module
from typing import Optional, Tuple

from .base import (
    ArmedExecution,
    Capability,
    ExitClass,
    MemoryEnforcer,
    MemoryFootprint,
    MemoryInfo,
    MemoryRequest,
    UsageBytes,
)
from .memory_info import LinuxMemoryInfo, NullMemoryInfo

logger = logging.getLogger(__name__)

#: The containment modes (the operator-facing names).
MODE_REQUIRE = "require"
MODE_AUTO = "auto"
MODE_TRACKED = "tracked"
CONTAINMENT_MODES = (MODE_REQUIRE, MODE_AUTO, MODE_TRACKED)

#: The enforcer names that are NAMED but NOT implemented — the refusal
#: says so explicitly rather than pretending the platform is unknown.
UNIMPLEMENTED_ENFORCERS = {
    "Darwin": "macos-rlimit",
    "Windows": "windows-jobobject",
}


def platform_name() -> str:
    """``platform.system()`` — ``'Linux'`` | ``'Darwin'`` | ``'Windows'``."""
    try:
        return str(_platform_module.system())
    except Exception:  # noqa: BLE001 — the registry never raises
        return "unknown"


#: The enforcer name → the envelope's ``containment`` label.
CONTAINMENT_LABELS = {
    "linux-cgroup": "service",
    "linux-tracked": "tracked",
}


def containment_label(enforcer_name: str) -> str:
    """The envelope's ``containment`` label for an enforcer name.

    ``service`` = the transient unit with ``MemoryMax`` (the kernel
    enforces); ``tracked`` = the sampling lane.
    """
    return CONTAINMENT_LABELS.get(str(enforcer_name), "tracked")


class NullMemoryFootprint(MemoryFootprint):
    """The UNKNOWN footprint — a platform with no accounting."""

    name = "null-anon-footprint"

    def anon_bytes(self) -> Optional[int]:
        return None


def memory_info() -> MemoryInfo:
    """The platform's available-memory source."""
    name = platform_name()
    if name == "Linux":
        return LinuxMemoryInfo()
    return NullMemoryInfo()


def daemon_footprint() -> MemoryFootprint:
    """The daemon's OWN anonymous-footprint source (the ``D`` term).

    Linux reads the ``anon`` line of the daemon's own cgroup
    ``memory.stat``; the ``/proc`` ``RssAnon`` sum is the portable
    fallback.  ``memory.current`` is deliberately NOT read (it includes
    reclaimable page cache).
    """
    name = platform_name()
    if name == "Linux":
        from .footprint import LinuxDaemonFootprint

        return LinuxDaemonFootprint()
    return NullMemoryFootprint()


def _linux_cgroup_enforcer(
    *, swap_max_bytes: int = 0, deny_unit_spawn: bool = False
):
    """The cgroup enforcer — WITH the operator's knobs.

    **Fix cycle B (C4).**  The factory used to construct
    ``LinuxCgroupEnforcer()`` with NO ARGUMENTS while the constructor
    accepts both knobs — so ``_deny_unit_spawn`` was ALWAYS False and
    ``_swap_max_bytes`` ALWAYS 0.  The documented opt-in fence
    (``RAM_GUARD_EXEC_DENY_UNIT_SPAWN``) gave an operator FALSE
    ASSURANCE: the flag was accepted, stored in the config and never
    reached the unit.
    """
    from .linux_cgroup import LinuxCgroupEnforcer

    return LinuxCgroupEnforcer(
        swap_max_bytes=int(swap_max_bytes or 0),
        deny_unit_spawn=bool(deny_unit_spawn),
    )


def _linux_tracked_enforcer():
    from .linux_tracked import LinuxTrackedEnforcer

    return LinuxTrackedEnforcer()


def resolve_enforcer(
    mode: str = MODE_REQUIRE,
    *,
    swap_max_bytes: int = 0,
    deny_unit_spawn: bool = False,
) -> Tuple[Optional[MemoryEnforcer], Capability]:
    """The registry's lookup → ``(enforcer, capability)``.

    ``enforcer is None`` ⇒ the capability carries the reason, and the
    caller REFUSES the execution with the typed envelope.  The reason
    always names the platform and the missing enforcer.

    **Fix cycle B (C4):** the two operator knobs are threaded HERE —
    they are the only way the cgroup enforcer can learn them.
    """
    name = platform_name()
    if name != "Linux":
        wanted = UNIMPLEMENTED_ENFORCERS.get(name, "none")
        reason = (
            "no memory enforcer for %s (%s not implemented)"
            % (name, wanted)
        )
        logger.error(
            "ram-guard: containment UNAVAILABLE — %s (mode=%s); the "
            "execution is REFUSED (fail-closed)",
            reason,
            mode,
        )
        return None, Capability(available=False, reason=reason, detail=name)

    if mode == MODE_TRACKED:
        enforcer = _linux_tracked_enforcer()
        capability = enforcer.probe()
        if not capability.available:
            return None, capability
        return enforcer, capability

    # ``require`` and ``auto`` both try the cgroup enforcer first.
    cgroup = _linux_cgroup_enforcer(
        swap_max_bytes=swap_max_bytes, deny_unit_spawn=deny_unit_spawn
    )
    capability = cgroup.probe()
    if capability.available:
        return cgroup, capability
    if mode == MODE_AUTO:
        # The STATED fallback — an ERROR event, never a silent downgrade.
        logger.error(
            "ram-guard: cgroup containment unavailable (%s) — falling back "
            "to the linux-tracked lane (mode=auto)",
            capability.reason,
        )
        tracked = _linux_tracked_enforcer()
        tracked_capability = tracked.probe()
        if not tracked_capability.available:
            return None, tracked_capability
        return tracked, Capability(
            available=True,
            reason="fallback:linux-tracked",
            detail=capability.reason,
        )
    # ``require`` — the refusal names the missing capability.
    logger.error(
        "ram-guard: containment UNAVAILABLE (%s) — the execution is "
        "REFUSED (mode=require); no weaker path is ever substituted",
        capability.reason,
    )
    return None, capability


__all__ = [
    "CONTAINMENT_LABELS",
    "CONTAINMENT_MODES",
    "MODE_AUTO",
    "MODE_REQUIRE",
    "MODE_TRACKED",
    "UNIMPLEMENTED_ENFORCERS",
    "ArmedExecution",
    "Capability",
    "ExitClass",
    "MemoryEnforcer",
    "MemoryInfo",
    "MemoryRequest",
    "UsageBytes",
    "containment_label",
    "memory_info",
    "platform_name",
    "resolve_enforcer",
]
