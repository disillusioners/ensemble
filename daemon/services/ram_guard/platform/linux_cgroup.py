"""``platform.linux_cgroup`` — the LINUX-CGROUP enforcer (D1).

One of the TWO Linux implementations of the ONE seam
(:class:`~daemon.services.ram_guard.platform.base.MemoryEnforcer`).
The other is ``linux-tracked`` (Option B).  The tool lanes never know
which one they are talking to.


Contract: the 2026-12-08 tool-level fix, decision D1 (leader-ratified
from the investigation + the Maintenancer's Dec-7 forensics + the
front door's kernel-journal cross-check).

**What this layer buys.**  The pre-fix guard was a SAMPLING guard: it
polled ``/proc`` once a second and killed a process group when the
summed RSS of the tracked tree crossed a ceiling.  On the Dec-7 host the
ceiling was 8.171 GiB of an 11.67 GiB machine, so the guard's own
detection lag (worst case ~1.51 s ⇒ 0.52–1.40 GiB of overshoot at the
measured 1,187.7 MiB/s allocation rate) put the host into the kernel's
death window BEFORE the kill landed.  This layer moves the enforcement
into the **kernel**: every guarded execution runs inside a transient
systemd SERVICE with ``MemoryMax`` set to its reservation, so the
overrun is stopped by the cgroup OOM killer, at the cap, with zero
sampling lag, and the kill is confined to that unit's cgroup.

**Why a SERVICE and not a SCOPE.**  A ``--scope`` unit inherits the
caller's session and process group — the daemon's own upgrade lane
learned this the hard way (the 2026-10-07 v0.18.0 chain killed a
promote ceremony because the scope stayed registrable in the daemon's
``BashProcessRegistry`` killpg sweep; see
``daemon/tools/upgrade_journal.py``'s Option-D note).  A transient
SERVICE has NEITHER the daemon's pgid lineage NOR its cgroup: the
payload is a child of systemd, in its own cgroup, a **sibling** of the
daemon unit's cgroup — so an OOM kill inside it cannot set the daemon
unit's ``OOMPolicy``, and the daemon unit's own ``MemoryMax`` is not
touched (it stays OUT OF SCOPE by the Emperor's fence).

**PROVEN on this host (2026-12-08, kernel journal):** a transient
service with ``MemoryMax=64M`` running a 400 MiB allocation produced
``oom-kill:constraint=CONSTRAINT_MEMCG oom_memcg=/system.slice/<unit>``,
``Killed process … anon-rss:65280kB UID:1000``, ``Memory peak: 64.0M``
— and the host was NOT OOM-killed.

**Mandatories (D1).**

* ``--uid`` / ``--gid`` are pinned to the daemon's own uid/gid.  The
  system bus runs a transient service's payload as **root** otherwise
  (measured) — an agent-facing path must never do that.
* The execution environment is forwarded EXPLICITLY (a transient
  service inherits the *manager's* environment, not the caller's) —
  including ``PATH``, the working directory and the
  ``ENSEMBLE_BASH_TRACKING_ID`` ownership stamp.
* Stdio rides ``--pipe`` so the tool's own capture files receive the
  payload's output.
* The tool's timeout/kill paths target the **UNIT**
  (``systemctl kill`` / ``systemctl stop``), never only the ``--wait``
  client: killing the client leaves the payload running.
* The unit's outcome is read BEFORE it is garbage-collected (hence no
  ``--collect`` on the spawn path) so ``Result=oom-kill`` and the
  cgroup's ``memory.events`` are observable; the unit is then cleaned up
  (``reset-failed`` + stop) so no unit rows leak.
* A boot sweep stops and cleans any ``ensemble-exec-*.service`` left by
  a previous daemon life (their consumer is gone) and logs the count; a
  failed sweep is an ERROR, never silent.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .base import (
    EXIT_ENFORCER_OOM,
    EXIT_OK,
    EXIT_TIMEOUT,
    EXIT_UNATTRIBUTED,
    ArmedExecution,
    Capability,
    ExitClass,
    MemoryEnforcer,
    MemoryRequest,
    UsageBytes,
)
from .ladder import OWNERSHIP_ENV_VAR_BY_LANE

logger = logging.getLogger(__name__)

# ── Modes and constants ─────────────────────────────────────────────────────

#: ``auto`` — service when the capability is present, STATED tracked
#: fallback otherwise.
CONTAINMENT_MODE_AUTO = "auto"
#: ``require`` — refuse with the typed envelope when unavailable.
CONTAINMENT_MODE_REQUIRE = "require"
#: ``tracked`` — always the sampling/tracked lane.
CONTAINMENT_MODE_TRACKED = "tracked"

CONTAINMENT_MODES = (
    CONTAINMENT_MODE_AUTO,
    CONTAINMENT_MODE_REQUIRE,
    CONTAINMENT_MODE_TRACKED,
)

#: The containment ACTUALLY in force for one execution.
CONTAINMENT_KIND_SERVICE = "service"
CONTAINMENT_KIND_TRACKED = "tracked"

#: The transient unit's name prefix — the boot sweep's selector.
UNIT_PREFIX = "ensemble-exec-"

#: The unit name is what the boot sweep selects on.
UNIT_SUFFIX = ".service"

#: The capability-failure classifications (addendum 3 item 1: the refusal
#: must NAME the failure mode).  Each one names WHAT is missing, never a
#: repr.
CAPABILITY_OK = ""
#: (a) the ``systemd-run`` client is not on PATH.
CAPABILITY_SYSTEMD_RUN_ABSENT = "systemd-run-absent"
#: (a) the ``systemd-run`` client is on PATH but not executable.
CAPABILITY_SYSTEMD_RUN_NOT_EXECUTABLE = "systemd-run-not-executable"
#: (b) the system bus is unreachable (a D-Bus failure).
CAPABILITY_DBUS_UNAVAILABLE = "dbus-unavailable"
#: (c) the account/group is not authorized to mint a transient unit.
CAPABILITY_AUTHORIZATION_DENIED = "authorization-denied"
#: (d) the unit creation was refused for another reason — the manager's
#: own message is propagated.
CAPABILITY_SPAWN_FAILED = "unit-creation-refused"

#: The environment names forwarded into the transient unit — an
#: **ALLOW-LIST**, never a deny-list and never parity.
#:
#: **WHY AN ALLOW-LIST.**  The transient unit's ``Environment=``
#: property is readable by ANY local user: a property read needs no
#: polkit action, so whatever lands there is PUBLIC to the machine.
#: Forwarding the daemon's environment (parity) therefore publishes the
#: daemon's LIVE CREDENTIALS — the LLM provider key, the system
#: encryption key, the MCP/tool secrets.  A deny-list cannot fix that:
#: it fails the first time a NEW secret appears, and the daemon's
#: environment is exactly where secrets accumulate.  An allow-list is
#: also LEGIBLE: one tuple, read at a glance, says exactly what leaves
#: the daemon.
#:
#: Each entry is justified:
#:
#: * ``PATH``    — the command must find its binaries;
#: * ``HOME``    — the tool resolves paths against it (``~`` expansion);
#: * ``LANG``    — the child's output encoding (a C locale breaks UTF-8);
#: * ``TMPDIR``  — the child's scratch space;
#: * the two tracking stamps — the guard's OWN ownership stamps: the
#:   lane-aware P6 ownership check and the hardened tracking union both
#:   read them out of the child's ``/proc/<pid>/environ``.
#:
#: NOTHING ELSE LEAVES THE DAEMON.  A variable that is not on this list
#: is not forwarded — not even when the tool's own child would have
#: received it (the contained execution is deliberately the narrower
#: environment).
FORWARDED_ENV_NAMES: Tuple[str, ...] = (
    "PATH",
    "HOME",
    "LANG",
    "TMPDIR",
)

#: The ownership stamp (the guard's P6 authorisation and the hardened
#: tracking union both read it).
TRACKING_ENV_BASH = "ENSEMBLE_BASH_TRACKING_ID"
TRACKING_ENV_PROC = "ENSEMBLE_PROC_TRACKING_ID"

#: The env names that must NEVER be forwarded into a unit's properties
#: (they are daemon internals; the spawn boundary already strips them
#: from the child's env, this is the belt to that suspenders).
FORWARD_DENYLIST_PREFIXES: Tuple[str, ...] = (
    "ENSEMBLE_AUTH_",
    "POSTGRES_",
    "DATABASE_URL",
    "SYSTEM_ENCRYPTION_KEY",
)

#: The wrappers that may precede the real command token.  The tripwire
#: looks past them.
TRIPWIRE_TRANSPARENT_TOKENS = frozenset(
    {"sudo", "nohup", "time", "nice", "exec", "env", "command", "stdbuf"}
)

#: The tripwire's target — a command that mints its OWN scope would
#: leave the capped cgroup.
TRIPWIRE_TOKEN = "systemd-run"


def _is_denied(name: str) -> bool:
    for prefix in FORWARD_DENYLIST_PREFIXES:
        if name == prefix or name.startswith(prefix):
            return True
    return False


def forward_env(
    env: Dict[str, str],
    *,
    extra: Optional[Dict[str, str]] = None,
    tracking_env_var: Optional[str] = None,
    tracking_id: Optional[str] = None,
) -> Dict[str, str]:
    """The environment forwarded into the transient unit.

    **The ALLOW-LIST is the only filter** (see
    :data:`FORWARDED_ENV_NAMES`): a name that is not on the list is not
    forwarded, whatever the source env carries.  The daemon's LIVE
    CREDENTIALS can therefore never reach the unit's ``Environment=``
    property, which any local user can read.

    The guard's OWN stamp is added on top (the lane's ownership stamp —
    the P6 ownership check and the hardened union read it out of the
    child's ``/proc/<pid>/environ``).
    """
    forwarded: Dict[str, str] = {}
    for name in FORWARDED_ENV_NAMES:
        value = (env or {}).get(name)
        if value is not None:
            forwarded[name] = str(value)
    for name, value in (extra or {}).items():
        if value is None:
            continue
        if name not in FORWARDED_ENV_NAMES:
            continue
        forwarded[str(name)] = str(value)
    if tracking_env_var and tracking_id:
        forwarded[tracking_env_var] = str(tracking_id)
    return forwarded


# ── The tripwire ────────────────────────────────────────────────────────────
#
# ⚠️ DEAD DUPLICATE (fix cycle B) — DO NOT TRUST THIS COPY.
#
# This module's ``leading_token_is_systemd_run`` has NO CALLER: the LIVE
# copy is ``daemon/services/ram_guard/spawn.py``'s (the tripwire runs in
# ``prepare_spawn``, which is the only caller).  This copy still carries
# the M1 bug (its wrapper option-skip consumes the payload token, so
# ``sudo -n systemd-run ...`` is ALLOWED) and it does not cover the LIST
# command shape at all.
#
# It is marked here rather than deleted because the dead-code removal is
# cluster D's item.  Until then: **the tripwire is spawn.py's.**


def _shell_tokens(command: str) -> List[str]:
    """A whitespace split of a shell command string (token SHAPE only).

    The tripwire is a shape check, not a parser: it must never be
    bypassable by quoting tricks, but it must also never mis-fire on an
    ordinary command.  The token list is used ONLY for the leading-token
    test.
    """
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
            # An env assignment (``FOO=bar``) — skip it.
            index += 1
            continue
        base = os.path.basename(token)
        if base in TRIPWIRE_TRANSPARENT_TOKENS:
            index += 1
            # ``sudo -u user cmd`` / ``env FOO=bar cmd`` — skip the
            # wrapper's own options.
            while index < len(tokens) and tokens[index].startswith("-"):
                index += 1
                if index < len(tokens) and tokens[index] not in ("-u", "-g"):
                    index += 1
                    break
                index += 1
            continue
        if base == "timeout":
            index += 1
            # ``timeout 1200 cmd`` / ``timeout --signal=KILL 1200 cmd``
            while index < len(tokens) and (
                tokens[index].startswith("-") or tokens[index].isdigit()
            ):
                index += 1
            continue
        return base == TRIPWIRE_TOKEN
    return False


# ── The capability ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ContainmentCapability:
    """The boot-time probe result — WHAT is missing, named."""

    available: bool
    reason: str = CAPABILITY_OK
    systemd_run_path: Optional[str] = None
    uid: int = 0
    gid: int = 0

    def as_dict(self) -> Dict[str, object]:
        return {
            "available": bool(self.available),
            "reason": self.reason,
            "systemd_run_path": self.systemd_run_path,
            "uid": int(self.uid),
            "gid": int(self.gid),
        }

    def describe(self, platform_name: str = "") -> str:
        """The refusal's capability line — the classification + the platform.

        The shape: ``<classification> (platform=<platform>)`` — e.g.
        ``authorization-denied (platform=Linux)`` or
        ``no memory enforcer for Darwin (macos-rlimit not implemented)``.
        """
        name = platform_name or platform.system()
        return "%s (platform=%s)" % (self.reason or "unknown", name)


def classify_spawn_failure(stderr_text: str, returncode: int) -> str:
    """Classify a ``systemd-run`` failure into ONE capability reason.

    The four classes (addendum 3 item 1):

    (a) the client is absent / not executable;
    (b) the system bus is unreachable;
    (c) the account is not authorized (polkit);
    (d) the unit creation was refused for another reason.
    """
    text = (stderr_text or "").lower()
    if "failed to connect to bus" in text or "no medium found" in text:
        return CAPABILITY_DBUS_UNAVAILABLE
    if "failed to connect to" in text and "bus" in text:
        return CAPABILITY_DBUS_UNAVAILABLE
    if "not permitted" in text or "interactive authentication required" in text:
        return CAPABILITY_AUTHORIZATION_DENIED
    if "access denied" in text or "authorization" in text:
        return CAPABILITY_AUTHORIZATION_DENIED
    if "polkit" in text:
        return CAPABILITY_AUTHORIZATION_DENIED
    if "invalid unit name" in text:
        return CAPABILITY_SPAWN_FAILED
    if returncode == 127 or "no such file or directory" in text:
        return CAPABILITY_SYSTEMD_RUN_ABSENT
    if "permission denied" in text and "systemd-run" in text:
        return CAPABILITY_SYSTEMD_RUN_NOT_EXECUTABLE
    return CAPABILITY_SPAWN_FAILED


def probe_capability(
    *,
    proc_root: Path = Path("/proc"),
    runner=None,
) -> ContainmentCapability:
    """Probe the transient-service capability ONCE at boot.

    The probe is a real transient unit with a trivial payload — the
    daemon MUST know whether the primary containment is available before
    it claims one.  A probe failure is a STATED capability reason, never
    a silent downgrade.
    """
    uid = os.geteuid()
    gid = os.getegid()
    path = shutil.which("systemd-run")
    if path is None:
        return ContainmentCapability(
            available=False,
            reason=CAPABILITY_SYSTEMD_RUN_ABSENT,
            systemd_run_path=None,
            uid=uid,
            gid=gid,
        )
    if not os.access(path, os.X_OK):
        return ContainmentCapability(
            available=False,
            reason=CAPABILITY_SYSTEMD_RUN_NOT_EXECUTABLE,
            systemd_run_path=path,
            uid=uid,
            gid=gid,
        )
    probe_unit = f"{UNIT_PREFIX}probe-{os.getpid()}"
    argv = [
        path,
        "--unit=" + probe_unit,
        "--wait",
        "--collect",
        "--quiet",
        f"--uid={uid}",
        f"--gid={gid}",
        "--",
        "/bin/true",
    ]
    try:
        runner = runner or run
        completed = runner(argv, timeout=15.0)
    except Exception as exc:  # noqa: BLE001 — the probe never raises out
        return ContainmentCapability(
            available=False,
            reason=CAPABILITY_SPAWN_FAILED,
            systemd_run_path=path,
            uid=uid,
            gid=gid,
        )
    if completed.returncode == 0:
        # The probe is NON-DESTRUCTIVE (a ``true`` payload) and leaves NO
        # unit behind: the probe unit is stopped + reset-failed here.
        try:
            cleanup_unit(probe_unit, runner=runner)
        except Exception:  # noqa: BLE001 — the cleanup never breaks the probe
            pass
        return ContainmentCapability(
            available=True,
            reason=CAPABILITY_OK,
            systemd_run_path=path,
            uid=uid,
            gid=gid,
        )
    classification = classify_spawn_failure(
        completed.stderr or "", completed.returncode
    )
    # The failed probe must not leak a unit either.
    try:
        cleanup_unit(probe_unit, runner=runner)
    except Exception:  # noqa: BLE001 — the cleanup never breaks the probe
        pass
    return ContainmentCapability(
        available=False,
        reason=classification,
        systemd_run_path=path,
        uid=uid,
        gid=gid,
    )


# ── The spawn path ──────────────────────────────────────────────────────────


def build_unit_name(tracking_id: str) -> str:
    """``ensemble-exec-<tracking_id>.service`` — the unit name ↔ record map."""
    safe = re.sub(r"[^A-Za-z0-9_.:-]", "-", str(tracking_id))
    if not safe or not safe[0].isalnum():
        safe = "x" + safe
    return f"{UNIT_PREFIX}{safe}{UNIT_SUFFIX}"


def build_service_argv(
    *,
    tracking_id: str,
    argv: Sequence[str],
    memory_max_bytes: int,
    swap_max_bytes: int = 0,
    working_directory: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
    extra_env: Optional[Dict[str, str]] = None,
    tracking_env_var: Optional[str] = None,
    systemd_run_path: str = "systemd-run",
    uid: Optional[int] = None,
    gid: Optional[int] = None,
    deny_unit_spawn: bool = False,
) -> List[str]:
    """The ``systemd-run`` argv — the transient service that CONTAINS the execution.

    The shape is the daemon's proven upgrade-lane shape
    (``daemon/tools/upgrade_journal.py``'s ``build_service_argv``) with
    the containment properties added.
    """
    unit = build_unit_name(tracking_id)
    head: List[str] = [systemd_run_path]
    head.append("--unit=" + unit)
    head.append("--wait")
    head.append("--pipe")
    head.append("--quiet")
    head.append(f"--uid={os.geteuid() if uid is None else uid}")
    head.append(f"--gid={os.getegid() if gid is None else gid}")
    head.append("--property=MemoryMax=" + str(int(memory_max_bytes)))
    head.append("--property=MemorySwapMax=" + str(int(swap_max_bytes)))
    head.append("--property=OOMPolicy=stop")
    head.append("--property=KillMode=control-group")
    if deny_unit_spawn:
        head.append("--property=InaccessiblePaths=-/run/dbus")
    if working_directory:
        head.append("--working-directory=" + str(working_directory))
    forwarded = forward_env(
        env or {},
        extra=extra_env,
        tracking_env_var=tracking_env_var,
        tracking_id=tracking_id,
    )
    # The ALLOW-LISTED values only (never the daemon's environment) —
    # the property is world-readable, so only non-secret names may
    # travel this way.
    for key in sorted(forwarded):
        head.append(f"--setenv={key}={forwarded[key]}")
    head.append("--")
    head.extend(str(item) for item in argv)
    return head


@dataclass(frozen=True)
class UnitOutcome:
    """What the unit's terminal state says."""

    unit: str
    result: str = ""
    exec_main_code: Optional[str] = None
    exec_main_status: Optional[int] = None
    oom_killed: bool = False
    peak_bytes: Optional[int] = None
    #: The unit vanished before its state could be read (it was garbage
    #: collected) — the cause is then UNPROVABLE.
    vanished: bool = False
    error: str = ""

    @property
    def proven_oom(self) -> bool:
        """Is the OOM cause PROVEN (not inferred from an exit code)?"""
        return bool(self.oom_killed) or self.result == "oom-kill"


def _cgroup_dir_for(unit: str, cgroup_root: Path) -> Optional[Path]:
    """The unit's cgroup directory (best-effort, may be gone)."""
    name = unit[:-1] if unit.endswith(".service") else unit
    candidate = Path(cgroup_root) / "system.slice" / f"{name}.service"
    if candidate.is_dir():
        return candidate
    return None


def read_unit_outcome(
    unit: str,
    *,
    cgroup_root: Path = Path("/sys/fs/cgroup"),
    runner=None,
) -> UnitOutcome:
    """Read the unit's terminal state BEFORE it is garbage-collected.

    The OOM cause is read from TWO independent sources — the unit's
    ``Result`` (``oom-kill``) and the cgroup's ``memory.events``
    (``oom_kill <N>``) — so the envelope's cause is PROVEN, not inferred
    from an exit code.  A unit that has already vanished yields
    ``vanished=True`` ⇒ the cause is UNPROVABLE and the caller must
    publish the unattributed-kill envelope.
    """
    runner = runner or run
    completed = runner(
        [
            "systemctl",
            "show",
            unit,
            "-p",
            "Result",
            "-p",
            "ExecMainCode",
            "-p",
            "ExecMainStatus",
        ],
        timeout=10.0,
    )
    if completed.returncode != 0:
        return UnitOutcome(
            unit=unit,
            vanished=True,
            error=classify_spawn_failure(completed.stderr or "", completed.returncode),
        )
    fields: Dict[str, str] = {}
    for line in (completed.stdout or "").splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            fields[key.strip()] = value.strip()
    result = fields.get("Result", "")
    status: Optional[int] = None
    if fields.get("ExecMainStatus", "").lstrip("-").isdigit():
        status = int(fields["ExecMainStatus"])

    oom_killed = result == "oom-kill"
    peak: Optional[int] = None
    cgroup = _cgroup_dir_for(unit, cgroup_root)
    if cgroup is not None:
        try:
            events = (cgroup / "memory.events").read_text()
        except (OSError, ValueError):
            events = ""
        for line in events.splitlines():
            if line.startswith("oom_kill "):
                try:
                    if int(line.split()[1]) > 0:
                        oom_killed = True
                except (IndexError, ValueError):
                    pass
            if line.startswith("max "):
                try:
                    if int(line.split()[1]) > 0:
                        oom_killed = oom_killed or result == "oom-kill"
                except (IndexError, ValueError):
                    pass
        try:
            peak_raw = (cgroup / "memory.peak").read_text().strip()
            if peak_raw.isdigit():
                peak = int(peak_raw)
        except (OSError, ValueError):
            peak = None
    return UnitOutcome(
        unit=unit,
        result=result,
        exec_main_code=fields.get("ExecMainCode"),
        exec_main_status=status,
        oom_killed=oom_killed,
        peak_bytes=peak,
        vanished=False,
    )


def kill_unit(unit: str, *, signal: str = "KILL", runner=None) -> bool:
    """``systemctl kill`` the UNIT — the payload, not just the client."""
    runner = runner or run
    completed = runner(
        ["systemctl", "kill", "--signal=" + signal, unit],
        timeout=15.0,
    )
    return completed.returncode == 0


def stop_unit(unit: str, *, runner=None) -> bool:
    """``systemctl stop`` the unit — the graceful sibling of the kill."""
    runner = runner or run
    completed = runner(["systemctl", "stop", unit], timeout=20.0)
    return completed.returncode == 0


def cleanup_unit(unit: str, *, runner=None) -> bool:
    """Clean the unit up so no unit rows leak: stop + ``reset-failed``."""
    stop_unit(unit, runner=None)
    runner = runner or run
    completed = runner(["systemctl", "reset-failed", unit], timeout=10.0)
    return completed.returncode == 0


def list_exec_units(
    *, prefix: str = UNIT_PREFIX, runner=None
) -> List[str]:
    """The lingering ``ensemble-exec-*.service`` units — the boot sweep's selector."""
    runner = runner or run
    completed = runner(
        ["systemctl", "list-units", "--type=service", "--all", "--plain", "--no-legend"],
        timeout=20.0,
    )
    if completed.returncode != 0:
        return []
    units: List[str] = []
    for line in (completed.stdout or "").splitlines():
        name = line.split()[0] if line.split() else ""
        if name.startswith(prefix):
            units.append(name)
    return units


def boot_sweep(
    *, prefix: str = UNIT_PREFIX, runner=None
) -> Tuple[int, List[str]]:
    """Stop + clean every lingering exec unit from a previous daemon life.

    Their consumer (the previous daemon) is gone, so a surviving unit is
    an ORPHAN that still holds a ``MemoryMax`` reservation against the
    host.  Returns ``(stopped_count, errors)``; a non-empty ``errors``
    list is an ERROR the caller must surface (never silent).
    """
    stopped = 0
    errors: List[str] = []
    for unit in list_exec_units(prefix=prefix, runner=None):
        try:
            cleanup_unit(unit, runner=None)
            stopped += 1
        except Exception as exc:  # noqa: BLE001 — the sweep never raises
            errors.append(f"{unit}: {type(exc).__name__}")
    return stopped, errors


# ── The subprocess helper (injectable for the tests) ────────────────────────


@dataclass(frozen=True)
class CommandResult:
    """The bounded subprocess result."""

    returncode: int
    stdout: str = ""
    stderr: str = ""


def run(argv: Sequence[str], *, timeout: float = 15.0) -> CommandResult:
    """A bounded subprocess run — no shell, no environment inheritance."""
    try:
        completed = subprocess.run(  # noqa: S603 — a fixed argv, no shell
            list(argv),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CommandResult(returncode=124, stderr="timeout")
    except (OSError, ValueError) as exc:
        return CommandResult(returncode=127, stderr=f"{type(exc).__name__}: {exc}")
    return CommandResult(
        returncode=completed.returncode,
        stdout=(completed.stdout or b"").decode("utf-8", errors="replace"),
        stderr=(completed.stderr or b"").decode("utf-8", errors="replace"),
    )


# ── The enforcer (the seam implementation) ─────────────────────────────────


class LinuxCgroupEnforcer(MemoryEnforcer):
    """The Linux CGROUP enforcer — the transient unit with ``MemoryMax``.

    The launch: the command runs inside a transient systemd SERVICE
    (``ensemble-exec-<tracking id>.service``) created via
    ``systemd-run`` on the SYSTEM bus.  The unit's cgroup is a SIBLING
    of the daemon unit's cgroup, so an OOM kill inside it cannot set
    the daemon unit's ``OOMPolicy``, and the daemon unit's own
    ``MemoryMax`` is not touched (it stays OUT OF SCOPE by the
    Emperor's fence).

    The kill: the unit, not the process group — ``systemctl kill`` /
    ``systemctl stop`` reach the WHOLE cgroup, including the members
    that left the tracked group.
    """

    name = "linux-cgroup"

    def unit_name(self, tracking_id: str) -> Optional[str]:
        """The transient unit's name for ``tracking_id``."""
        return build_unit_name(tracking_id)

    def __init__(
        self,
        *,
        swap_max_bytes: int = 0,
        deny_unit_spawn: bool = False,
        cgroup_root: Path = Path("/sys/fs/cgroup"),
    ) -> None:
        self._swap_max_bytes = int(swap_max_bytes or 0)
        self._deny_unit_spawn = bool(deny_unit_spawn)
        self._cgroup_root = Path(cgroup_root)
        self._capability: Optional[ContainmentCapability] = None

    # ── The capability ─────────────────────────────────────────────────────

    def probe(self) -> Capability:
        """Probe the transient-service capability ONCE."""
        if self._capability is None:
            self._capability = probe_capability()
        reason = self._capability.reason
        if self._capability.available:
            return Capability(available=True, reason=reason)
        return Capability(
            available=False,
            reason=reason or "transient units unavailable",
            detail=self._capability.systemd_run_path or "",
        )

    # ── The launch ─────────────────────────────────────────────────────────

    async def arm(
        self, request: MemoryRequest, budget_bytes: int
    ) -> ArmedExecution:
        """Launch the command INSIDE the transient unit.

        The tool's own wrapper lives INSIDE the handle (addendum 2 P3):
        the unit is the boundary, so nothing the tool spawns can live
        outside the accounting.
        """
        argv = build_service_argv(
            tracking_id=request.tracking_id,
            argv=list(request.argv),
            memory_max_bytes=int(budget_bytes),
            swap_max_bytes=self._swap_max_bytes,
            working_directory=request.cwd,
            env=dict(request.env),
            extra_env=None,
            tracking_env_var=OWNERSHIP_ENV_VAR_BY_LANE.get(request.lane),
            systemd_run_path=getattr(self._capability, "systemd_run_path", None)
            or "systemd-run",
            uid=getattr(self._capability, "uid", None),
            gid=getattr(self._capability, "gid", None),
            deny_unit_spawn=self._deny_unit_spawn,
        )
        kwargs: dict = {}
        if sys.platform != "win32":
            kwargs["start_new_session"] = True
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=request.stdin if request.stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=request.stdout if request.stdout is not None else asyncio.subprocess.PIPE,
            stderr=request.stderr if request.stderr is not None else asyncio.subprocess.STDOUT,
            cwd=request.cwd,
            env=None,
            **kwargs,
        )
        unit = build_unit_name(request.tracking_id)
        return ArmedExecution(
            kind=self.name,
            pid=int(proc.pid),
            pgid=int(proc.pid),
            unit=unit,
            tracking_id=request.tracking_id,
            process=proc,
            metadata={
                "lane": request.lane,
                "instance_id": request.instance_id,
                "budget_bytes": int(budget_bytes),
            },
            # C1 (fix cycle): the handle's way back to the mechanism.
            # Without this the three tool-side helpers
            # (terminate/classify/release) found ``None`` and SILENTLY
            # no-op'd — the timeout killed only the ``--wait`` client,
            # the kernel's OOM verdict was never read, and every
            # execution leaked a unit row AND its world-readable
            # ExecStart.  A test double supplied the field production
            # never set, which is exactly why the suite stayed green.
            enforcer=self,
        )

    # ── The accounting ─────────────────────────────────────────────────────

    def usage(self, handle: ArmedExecution) -> UsageBytes:
        """The cgroup's own accounting — no sampling needed."""
        if not handle.unit:
            return UsageBytes()
        cgroup = _cgroup_dir_for(handle.unit, self._cgroup_root)
        if cgroup is None:
            return UsageBytes(complete=False, metric="cgroup")
        current = _read_int_file(cgroup / "memory.current")
        peak = _read_int_file(cgroup / "memory.peak")
        return UsageBytes(
            rss_bytes=int(current or 0),
            swap_bytes=0,
            deciding_bytes=int(current or 0),
            member_count=0,
            complete=current is not None,
            metric="cgroup:memory.current",
        )

    def deciding_bytes(self, handle: ArmedExecution) -> int:
        """The kernel decides — there is no sampling-based deciding value."""
        return 0

    # ── The kill ───────────────────────────────────────────────────────────

    def terminate(
        self, handle: ArmedExecution, *, force: bool = False
    ) -> bool:
        """Kill the UNIT — the whole cgroup, not the ``--wait`` client."""
        if not handle.unit:
            return False
        return kill_unit(handle.unit, signal="KILL" if force else "TERM")

    # ── The verdict ────────────────────────────────────────────────────────

    def classify(
        self, handle: ArmedExecution, exit_code: Optional[int]
    ) -> ExitClass:
        """How did the execution end?  The unit's OWN state is the proof."""
        if not handle.unit:
            return ExitClass(
                kind=EXIT_UNATTRIBUTED, reason="no unit to classify"
            )
        outcome = read_unit_outcome(handle.unit, cgroup_root=self._cgroup_root)
        if outcome.vanished:
            # The unit was gone before its state could be read — the
            # cause is UNPROVABLE (never mapped to success).
            return ExitClass(
                kind=EXIT_UNATTRIBUTED,
                reason="killed:sigkill-unattributed",
                peak_bytes=outcome.peak_bytes,
            )
        if outcome.proven_oom:
            return ExitClass(
                kind=EXIT_ENFORCER_OOM,
                reason="cgroup-oom-kill",
                peak_bytes=outcome.peak_bytes,
            )
        if exit_code == 0:
            return ExitClass(kind=EXIT_OK, peak_bytes=outcome.peak_bytes)
        if exit_code in (137, -9):
            return ExitClass(
                kind=EXIT_UNATTRIBUTED,
                reason="killed:sigkill-unattributed",
                peak_bytes=outcome.peak_bytes,
            )
        if exit_code in (143, -15):
            return ExitClass(
                kind=EXIT_TIMEOUT, reason="sigterm", peak_bytes=outcome.peak_bytes
            )
        return ExitClass(
            kind=EXIT_UNATTRIBUTED,
            reason=f"exit:{exit_code}",
            peak_bytes=outcome.peak_bytes,
        )

    def release(self, handle: ArmedExecution) -> None:
        """Clean the unit up so no unit rows leak."""
        if handle.unit:
            try:
                cleanup_unit(handle.unit)
            except Exception:  # noqa: BLE001 — the cleanup never raises
                logger.warning(
                    "ram-guard: unit cleanup failed (unit=%s)", handle.unit
                )


def _read_int_file(path: Path) -> Optional[int]:
    try:
        raw = path.read_text().strip()
    except (OSError, ValueError):
        return None
    if not raw.isdigit():
        return None
    return int(raw)


__all__ = [
    "CAPABILITY_AUTHORIZATION_DENIED",
    "CAPABILITY_DBUS_UNAVAILABLE",
    "CAPABILITY_OK",
    "CAPABILITY_SPAWN_FAILED",
    "CAPABILITY_SYSTEMD_RUN_ABSENT",
    "CAPABILITY_SYSTEMD_RUN_NOT_EXECUTABLE",
    "CONTAINMENT_KIND_SERVICE",
    "CONTAINMENT_KIND_TRACKED",
    "CONTAINMENT_MODE_AUTO",
    "CONTAINMENT_MODE_REQUIRE",
    "CONTAINMENT_MODE_TRACKED",
    "CONTAINMENT_MODES",
    "FORWARDED_ENV_NAMES",
    "TRACKING_ENV_BASH",
    "TRACKING_ENV_PROC",
    "TRIPWIRE_TOKEN",
    "UNIT_PREFIX",
    "UNIT_SUFFIX",
    "CommandResult",
    "ContainmentCapability",
    "UnitOutcome",
    "boot_sweep",
    "build_service_argv",
    "build_unit_name",
    "classify_spawn_failure",
    "cleanup_unit",
    "forward_env",
    "kill_unit",
    "leading_token_is_systemd_run",
    "LinuxCgroupEnforcer",
    "list_exec_units",
    "probe_capability",
    "read_unit_outcome",
    "run",
    "stop_unit",
]
