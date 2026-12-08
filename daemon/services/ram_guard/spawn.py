"""``spawn`` — the tool-facing ADMISSION + ARMING path (the portable core).

Contract: the 2026-12-08 tool-level fix, D1/D2/D3/D6 + addendum 2
(the portability seam).

**This module is the ONLY thing the tool lanes import** (besides the
envelope producer).  It contains no ``systemd``, no ``/proc``, no
process-group and no signal logic — it resolves the platform's
enforcer through the seam and hands the tool an
:class:`ArmedExecution`.

**The order of the gates (fail-closed, D5 + addendum 2 P2).**

1. **The tripwire** — a command whose leading token is ``systemd-run``
   is REFUSED (``unit-spawn-refused``): it would mint its own scope and
   leave the capped cgroup.  This is a tripwire, not a boundary.
2. **The admission** — the per-execution ceiling (D2) and the fleet /
   lane reservation (D3).  A budget refusal happens BEFORE the spawn:
   the command is never started.
3. **The containment** — the platform's enforcer, resolved through the
   seam's registry.  When no enforcer can be armed, the execution is
   REFUSED with the typed envelope naming the missing capability
   (platform + enforcer) — never silently downgraded.

Nothing here can degrade to "no limit": every refusal is typed and
every fallback is STATED.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .platform import (
    MODE_AUTO,
    MODE_REQUIRE,
    MODE_TRACKED,
    resolve_enforcer,
)
from .platform.base import (
    ArmedExecution,
    Capability,
    MemoryEnforcer,
    MemoryRequest,
)
from .errors import CONTAINMENT_UNAVAILABLE
from .reasons import (
    OWNERSHIP_ENV_VAR_BY_LANE,
    REASON_BUDGET_EXHAUSTED,
    REASON_CONTAINMENT_UNAVAILABLE,
    REASON_UNIT_SPAWN_REFUSED,
)

logger = logging.getLogger(__name__)

#: The wrappers that may precede the real command token.  The tripwire
#: looks past them.
TRIPWIRE_TRANSPARENT_TOKENS = frozenset(
    {"sudo", "nohup", "time", "nice", "exec", "env", "command", "stdbuf"}
)

#: The tripwire's target — a command that mints its OWN scope would
#: leave the capped cgroup.
TRIPWIRE_TOKEN = "systemd-run"


def _shell_tokens(command: str) -> List[str]:
    """A whitespace split of a shell command string (token SHAPE only)."""
    import re

    return [token for token in re.split(r"[\s;&|()]+", command) if token]


def leading_token_is_systemd_run(command: str) -> bool:
    """Is the command's LEADING token ``systemd-run``?

    The check looks past env assignments (``FOO=bar cmd``) and past the
    transparent wrappers (``sudo``, ``nohup``, ``time``, ``nice``,
    ``exec``, ``env``, ``command``, ``stdbuf``) and past a ``timeout N``
    prefix.  It is a **tripwire, not a boundary** — D1 is explicit that
    it narrows one escape, not all of them.
    """
    tokens = _shell_tokens(command)
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if "=" in token and not token.startswith("=") and "/" not in token:
            index += 1
            continue
        base = token.rsplit("/", 1)[-1]
        if base in TRIPWIRE_TRANSPARENT_TOKENS:
            index += 1
            while index < len(tokens) and tokens[index].startswith("-"):
                index += 1
                if index < len(tokens) and tokens[index] not in ("-u", "-g"):
                    index += 1
                    break
                index += 1
            continue
        if base == "timeout":
            index += 1
            while index < len(tokens) and (
                tokens[index].startswith("-") or tokens[index].isdigit()
            ):
                index += 1
            continue
        return base == TRIPWIRE_TOKEN
    return False


def describe_capability(capability: Capability) -> str:
    """The capability classification + the platform — the refusal text.

    ``"unavailable: <reason> (platform=<platform>)"`` — the operator
    learns BOTH that the capability is missing AND on which platform.
    """
    available = bool(getattr(capability, "available", False))
    reason = str(getattr(capability, "reason", "") or "")
    detail = str(getattr(capability, "detail", "") or "")
    classification = "available" if available else "unavailable"
    text = "%s: %s" % (classification, reason) if reason else classification
    if detail:
        text = "%s (platform=%s)" % (text, detail)
    return text


@dataclass
class PreparedSpawn:
    """The outcome of the shared preparation — what the lane must do next."""

    #: The admission succeeded (the execution may be started).
    admitted: bool = False
    #: The typed refusal reason (when not admitted).
    reason: Optional[str] = None
    #: The per-execution ceiling (the unit's ``MemoryMax``).
    ceiling_bytes: int = 0
    #: The ceiling's derivation source.
    ceiling_source: str = ""
    #: The budget block.
    budget: Dict[str, int] = field(default_factory=dict)
    #: The lane key the reservation was taken against.
    lane_key: str = "daemon"
    #: The enforcer's name (``linux-cgroup`` / ``linux-tracked``) — or
    #: the NOTHING-ARMED label on a refusal (``unavailable``).  A refusal
    #: must NEVER read ``tracked``: nothing was armed.
    containment: str = CONTAINMENT_UNAVAILABLE
    #: The platform's enforcer — ``None`` on a refusal.
    enforcer: Optional[MemoryEnforcer] = None
    #: The capability the registry reported.
    capability: Capability = field(default_factory=lambda: Capability(False))
    #: The request the enforcer will execute.
    request: Optional[MemoryRequest] = None
    #: The transient unit's name (the cgroup enforcer only).
    unit: Optional[str] = None
    #: The capability that made the containment unavailable.
    capability_reason: str = ""


def command_to_argv(command: Any) -> List[str]:
    """The command as an ARGV — the shape every enforcer executes.

    A shell string becomes ``["/bin/sh", "-c", command]`` — exactly what
    ``asyncio.create_subprocess_shell`` runs — so the contained and the
    uncontained paths execute the SAME thing.
    """
    if isinstance(command, (list, tuple)):
        return [str(item) for item in command]
    return ["/bin/sh", "-c", str(command)]


def prepare_spawn(
    *,
    guard,
    tracking_id: str,
    instance_id: Optional[str],
    lane: str,
    command: Any,
    workdir: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
    extra_env: Optional[Dict[str, str]] = None,
    stdin: Any = None,
    stdout: Any = None,
    stderr: Any = None,
    ceiling_bytes: Optional[int] = None,
) -> PreparedSpawn:
    """The shared preparation — the tripwire, the admission, the enforcer.

    ``guard`` is the :class:`~daemon.services.ram_guard.guard.RamGuard`
    (or ``None`` when the guard is OFF — then the lane spawns directly,
    exactly as before).
    """
    # ── 1. THE TRIPWIRE ──
    if isinstance(command, str) and leading_token_is_systemd_run(command):
        logger.error(
            "ram-guard: tripwire REFUSED the command (tracking_id=%s "
            "reason=%s) — a leading 'systemd-run' would mint its own scope "
            "and leave the capped cgroup",
            tracking_id,
            REASON_UNIT_SPAWN_REFUSED,
        )
        return PreparedSpawn(
            admitted=False,
            reason=REASON_UNIT_SPAWN_REFUSED,
        )

    if guard is None:
        # The guard is OFF — the lanes spawn directly (the pre-existing
        # behaviour; the guard's OFF posture is a complete no-op).
        return PreparedSpawn(admitted=True, containment="none")

    # ── 2. THE ADMISSION ──
    outcome = guard.admit(
        tracking_id=tracking_id,
        instance_id=instance_id,
        lane=lane,
        ceiling_bytes=ceiling_bytes,
    )
    if not outcome.admitted:
        return PreparedSpawn(
            admitted=False,
            reason=outcome.reason or REASON_BUDGET_EXHAUSTED,
            ceiling_source=outcome.ceiling_source,
            budget=outcome.budget,
            lane_key=outcome.lane_key,
        )

    # ── 3. THE ENFORCER (the platform seam) ──
    mode = getattr(guard, "containment_mode", MODE_REQUIRE)
    enforcer, capability = guard.resolve_enforcer(mode)
    if enforcer is None:
        reason_text = capability.reason or "no enforcer"
        capability_text = describe_capability(capability)
        logger.error(
            "ram-guard: containment UNAVAILABLE (tracking_id=%s reason=%s) "
            "— the execution is REFUSED; no uncontained execution is ever "
            "started",
            tracking_id,
            reason_text,
        )
        return PreparedSpawn(
            admitted=False,
            reason=REASON_CONTAINMENT_UNAVAILABLE,
            capability_reason=capability_text,
            capability=capability_text,
            containment=CONTAINMENT_UNAVAILABLE,
            ceiling_source=outcome.ceiling_source,
            budget=outcome.budget,
            lane_key=outcome.lane_key,
        )

    request = MemoryRequest(
        argv=command_to_argv(command),
        cwd=workdir,
        env=dict(env or {}),
        stdin=stdin,
        stdout=stdout,
        stderr=stderr,
        shell=False,
        tracking_id=tracking_id,
        lane=lane,
        instance_id=instance_id,
    )
    prepared = PreparedSpawn(
        admitted=True,
        ceiling_bytes=outcome.ceiling_bytes,
        ceiling_source=outcome.ceiling_source,
        budget=outcome.budget,
        lane_key=outcome.lane_key,
        containment=getattr(enforcer, "name", "unknown"),
        enforcer=enforcer,
        capability=capability,
        request=request,
    )
    # The unit name comes from the ENFORCER (it owns its naming scheme)
    # — the core never imports a platform implementation.
    unit_namer = getattr(enforcer, "unit_name", None)
    if callable(unit_namer):
        prepared.unit = unit_namer(tracking_id)
    return prepared


def terminate_armed(armed: Optional[ArmedExecution], *, force: bool = True) -> bool:
    """Kill the execution THROUGH the enforcer — never a raw signal.

    The tool lanes never touch a process group or a signal number: the
    enforcer translates ``force`` into its platform's mechanism (the
    cgroup unit kill, the tracked union kill, and later the macOS
    rlimit / the Windows job object).
    """
    if armed is None:
        return False
    enforcer = getattr(armed, "enforcer", None)
    if enforcer is None:
        return False
    try:
        return bool(enforcer.terminate(armed, force=force))
    except Exception:  # noqa: BLE001 — the kill never raises into the tool
        logger.warning(
            "ram-guard: enforcer terminate failed (unit=%s)", armed.unit, exc_info=True
        )
        return False


def classify_armed(
    armed: Optional[ArmedExecution], exit_code: Optional[int]
) -> Any:
    """How did the execution end?  Through the enforcer (the proof)."""
    if armed is None:
        return None
    enforcer = getattr(armed, "enforcer", None)
    if enforcer is None:
        return None
    try:
        return enforcer.classify(armed, exit_code)
    except Exception:  # noqa: BLE001 — the verdict never raises into the tool
        return None


def release_armed(armed: Optional[ArmedExecution]) -> None:
    """Release the execution's resources (the unit cleanup)."""
    if armed is None:
        return
    enforcer = getattr(armed, "enforcer", None)
    if enforcer is None:
        return
    try:
        enforcer.release(armed)
    except Exception:  # noqa: BLE001 — the release never raises into the tool
        logger.warning(
            "ram-guard: enforcer release failed (unit=%s)", armed.unit, exc_info=True
        )


__all__ = [
    "ArmedExecution",
    "PreparedSpawn",
    "classify_armed",
    "command_to_argv",
    "leading_token_is_systemd_run",
    "prepare_spawn",
    "release_armed",
    "terminate_armed",
]
