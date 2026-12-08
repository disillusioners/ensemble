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
from typing import Any, Callable, Dict, List, Optional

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
            # M1 (fix cycle B): consume ONLY the wrapper's own FLAGS.
            # The old loop consumed the token AFTER the flag, so the
            # PAYLOAD token was skipped and `sudo -n systemd-run ...`
            # was ALLOWED — a fail-open.  A flag that takes a VALUE
            # consumes that value (and only that value): `-u`/`--user`
            # and `-g`/`--group`.
            while index < len(tokens) and tokens[index].startswith("-"):
                flag = tokens[index]
                index += 1
                if flag in ("-u", "--user", "-g", "--group"):
                    if index < len(tokens) and not tokens[index].startswith("-"):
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


def command_tokens(command: Any) -> List[str]:
    """The command's TOKENS — BOTH shapes, one tokeniser.

    **Fix cycle B (C3).**  A shell STRING is split on the shell
    separators; a LIST/TUPLE is an ARGV already — its elements are the
    tokens and are NOT split further (an element may legitimately
    contain a space or a ``;``).
    """
    if isinstance(command, (list, tuple)):
        return [str(item) for item in command]
    return _shell_tokens(str(command))


def command_mints_unit(command: Any) -> str:
    """Does the command mint its OWN unit/scope?  → the offending token.

    **Fix cycle B (C3) — the containment bypass.**  The tripwire used to
    look at the LEADING token of a STRING only.  Both tool lanes accept
    a ``List[str]`` and ``command_to_argv`` passes a list straight
    through, so a LIST whose first element was ``systemd-run`` minted
    its own unit INSIDE the capped unit — a sibling under
    ``/system.slice/`` with no ``MemoryMax``: the payload escaped BOTH
    the cap and the accounting.

    So the check now covers BOTH shapes and looks at EVERY token, not
    just the first: ``sudo -n systemd-run ...``, ``env -i systemd-run
    ...`` and ``sh -c 'systemd-run ...'`` are all refused.

    **The residual is stated, not hidden.**  This is a TEXT tripwire: an
    obfuscated payload (a variable, a base64 blob, a shell function) can
    still smuggle the call past it.  The real boundaries are the unit's
    ``MemoryMax`` (the cap still applies) and the opt-in
    ``InaccessiblePaths=-/run/dbus`` fence (``RAM_GUARD_EXEC_DENY_UNIT_SPAWN``,
    which denies the SYSTEM bus — it does NOT cover the user bus).  The
    tripwire narrows one escape; it is not a boundary.

    The check is deliberately OVER-STRICT: any argv element whose
    basename is ``systemd-run`` is refused, even as a plain argument to
    another program (``echo systemd-run``).  A false refusal is visible
    and harmless; a false pass is a containment bypass.
    """
    for token in command_tokens(command):
        base = token.rsplit("/", 1)[-1]
        if base == TRIPWIRE_TOKEN:
            return token
        # A list element may CARRY a shell command (``sh -c "systemd-run
        # ..."``): scan its content too, so the shape is not a bypass.
        if len(token.split()) > 1:
            for inner in _shell_tokens(token):
                if inner.rsplit("/", 1)[-1] == TRIPWIRE_TOKEN:
                    return inner
    return ""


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
    #: The bytes this preparation RESERVED at admission (fix cycle C2).
    #: ``0`` when nothing was reserved (a tripwire refusal, an OFF guard).
    reserved_bytes: int = 0
    #: Returns that reservation to the ledger.  ``None`` ⇒ nothing to
    #: return (already returned, or nothing was reserved).
    release_fn: Optional[Callable[[], None]] = None


def command_to_argv(command: Any) -> List[str]:
    """The command as an ARGV — the shape every enforcer executes.

    A shell string becomes ``["/bin/sh", "-c", command]`` — exactly what
    ``asyncio.create_subprocess_shell`` runs — so the contained and the
    uncontained paths execute the SAME thing.
    """
    if isinstance(command, (list, tuple)):
        return [str(item) for item in command]
    return ["/bin/sh", "-c", str(command)]


def _release_reservation(guard, *, lane_key: str, reserved_bytes: int) -> None:
    """Return an admission's reservation to the guard's ledger.

    NEVER raises into the spawn path: the ledger is the guard's, and a
    failure to return a grant must not turn a typed refusal into a
    crash.  The guard's own method is idempotent per-record; this helper
    is the spawn-side half of fix cycle C2.
    """
    reserved = int(reserved_bytes or 0)
    if reserved <= 0 or guard is None:
        return
    try:
        guard.release_reservation(lane_key=lane_key, reserved_bytes=reserved)
    except Exception:  # noqa: BLE001 — never raise into the spawn path
        logger.warning(
            "ram-guard: could not return the reserved %d bytes to the "
            "budget (lane=%s) — the ledger may leak this grant",
            reserved,
            lane_key,
            exc_info=True,
        )


def release_prepared(prepared: Optional[PreparedSpawn]) -> None:
    """Return a PREPARED spawn's reservation — the spawn-failure path.

    Called when ``arm()`` raised or returned nothing: the reservation was
    taken at admission and the execution never started, so the grant must
    go back BEFORE the caller reports the failure.
    """
    if prepared is None:
        return
    hook = getattr(prepared, "release_fn", None)
    if not callable(hook):
        return
    prepared.release_fn = None  # at most once
    try:
        hook()
    except Exception:  # noqa: BLE001 — never raise into the spawn path
        logger.warning(
            "ram-guard: release_prepared failed (lane=%s) — the ledger may "
            "leak this grant",
            getattr(prepared, "lane_key", "?"),
            exc_info=True,
        )


async def arm_prepared(prepared: PreparedSpawn) -> ArmedExecution:
    """``arm()`` WITH the reservation returned when the arm fails.

    The reservation is taken at admission; if the enforcer cannot launch
    the execution the grant must go back, or the ledger leaks one
    reservation per failed spawn (fix cycle C2).
    """
    enforcer = prepared.enforcer
    if enforcer is None:
        release_prepared(prepared)
        raise RuntimeError("arm_prepared: the prepared spawn carries no enforcer")
    try:
        armed = await enforcer.arm(prepared.request, prepared.ceiling_bytes)
    except Exception:
        release_prepared(prepared)
        raise
    if armed is None:
        release_prepared(prepared)
    return armed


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
    # C3 (fix cycle B): BOTH command shapes (a shell STRING and a
    # LIST[str] argv) and EVERY token — a list whose first element was
    # 'systemd-run' minted its own unit inside the capped unit.
    _mints = command_mints_unit(command)
    if _mints:
        logger.error(
            "ram-guard: tripwire REFUSED the command (tracking_id=%s "
            "reason=%s) — '%s' would mint its own scope and leave the "
            "capped cgroup",
            tracking_id,
            REASON_UNIT_SPAWN_REFUSED,
            _mints,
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
        # C2 (fix cycle): the admission RESERVED — give it back.  Without
        # this a `containment-unavailable` refusal leaks a grant and the
        # NEXT spawn is refused with `budget-exhausted`, MASKING the real
        # reason.  The release happens BEFORE the refusal is returned so
        # the typed reason survives.
        _release_reservation(
            guard,
            lane_key=outcome.lane_key,
            reserved_bytes=outcome.reserved_bytes,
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
        reserved_bytes=int(getattr(outcome, "reserved_bytes", 0) or 0),
        release_fn=(
            lambda: _release_reservation(
                guard,
                lane_key=outcome.lane_key,
                reserved_bytes=outcome.reserved_bytes,
            )
        ),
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
        # C1 (fix cycle): a SILENT False here is what made the
        # production containment inert — the tool returned "timeout"
        # while the payload kept running.  It is LOUD now.
        logger.error(
            "ram-guard: terminate_armed has NO enforcer on the handle "
            "(unit=%s, tracking_id=%s) — the kill was NOT delivered; "
            "the payload may still be running",
            getattr(armed, "unit", None),
            getattr(armed, "tracking_id", None),
        )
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
        # C1 (fix cycle): without this the kernel's cgroup-OOM verdict
        # was never read and the incident record LIED (ram_killed False).
        logger.error(
            "ram-guard: classify_armed has NO enforcer on the handle "
            "(unit=%s, tracking_id=%s) — the verdict is UNPROVABLE",
            getattr(armed, "unit", None),
            getattr(armed, "tracking_id", None),
        )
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
        # C1 (fix cycle): without this every execution leaked a unit row
        # AND its world-readable ExecStart for the daemon's lifetime.
        logger.error(
            "ram-guard: release_armed has NO enforcer on the handle "
            "(unit=%s, tracking_id=%s) — the unit was NOT cleaned up",
            getattr(armed, "unit", None),
            getattr(armed, "tracking_id", None),
        )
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
    "arm_prepared",
    "classify_armed",
    "command_mints_unit",
    "command_tokens",
    "command_to_argv",
    "leading_token_is_systemd_run",
    "release_prepared",
    "prepare_spawn",
    "release_armed",
    "terminate_armed",
]
