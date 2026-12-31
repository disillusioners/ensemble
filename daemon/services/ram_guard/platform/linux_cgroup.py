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

**Bus (2026-12-19).**  Transient units are minted on the **USER**
manager by default (``ENSEMBLE_TRANSIENT_BUS``: ``auto``/``user``/
``system``; policy in :mod:`daemon.services.ram_guard.platform.systemd_bus`).
The user manager needs no polkit grant and runs the payload as the
daemon's own uid, so **no ``--uid`` / ``--gid`` is passed there** (the user
manager refuses identity switching with ``216/GROUP``).  The LEGACY system
bus survives as an explicit opt-in / loud auto-fallback for root-daemon
hosts; reads, kills and the boot sweep accept units from BOTH managers
during the transition.

**Mandatories (D1).**

* On the LEGACY system bus, ``--uid`` / ``--gid`` are pinned to the
  daemon's own uid/gid.  The system bus runs a transient service's
  payload as **root** otherwise (measured) — an agent-facing path must
  never do that.  The USER bus needs no pin (it already runs as the
  caller; passing ``--uid`` there fails).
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
import inspect
import logging
import os
import re
import platform
import shutil
import subprocess
import sys
import time
import tempfile
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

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

#: The ONE bus + cgroup-leaf helper (user-bus migration, 2026-12-19).
#: A transient unit is minted on the USER manager by default; the legacy
#: SYSTEM bus survives only as an explicit opt-in / loud auto-fallback
#: (the over-broad polkit grant that made system-bus minting possible is
#: being revoked).  The helper is a STDLIB-ONLY leaf inside this package's
#: platform seam (``systemd_bus``) — the import freeze forbids
#: ``ram_guard → daemon``, so it cannot live in ``daemon/systemd_transient``
#: (which is now a thin re-export shim over it).  Imported as a module so
#: the bus knobs stay patchable in tests.
from . import systemd_bus as _st

logger = logging.getLogger(__name__)

# ── Modes and constants ─────────────────────────────────────────────────────
#
# The CONTAINMENT MODES live ONCE, in ``platform/__init__.py``
# (``MODE_REQUIRE`` / ``MODE_AUTO`` / ``MODE_TRACKED`` /
# ``CONTAINMENT_MODES``).  This module carried a SECOND, duplicate set of
# constants (``CONTAINMENT_MODE_*``) with NO caller — two sources of
# truth for the same three strings, free to drift.  DELETED (fix
# cluster D); ``git grep`` proved zero callers before the removal.

#: The containment ACTUALLY in force for one execution.
CONTAINMENT_KIND_SERVICE = "service"
CONTAINMENT_KIND_TRACKED = "tracked"

#: The transient unit's name prefix — the boot sweep's selector.
UNIT_PREFIX = "ensemble-exec-"

#: The unit name is what the boot sweep selects on.
UNIT_SUFFIX = ".service"

#: The bus a transient unit is minted on.  ``BUS_USER`` is the default
#: (the user manager needs no polkit grant); ``BUS_SYSTEM`` is the legacy
#: system-bus path, reachable only via an explicit operator opt-in or the
#: loud auto-fallback in :func:`resolve_spawn_bus`.
BUS_USER = _st.BUS_USER
BUS_SYSTEM = _st.BUS_SYSTEM

#: The manager a recorded cgroup path belongs to (B1): a synthetic handle
#: built from a SpawnRecord carries no metadata bus, but the record's last
#: observed cgroup path still says WHERE its unit lives.  The derivation is
#: the shared leaf matcher's (:func:`systemd_bus.bus_from_cgroup_path`) —
#: never an ad-hoc parser here.
bus_from_cgroup_path = _st.bus_from_cgroup_path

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
#: * ``DISK_SWEEP_FENCE_HOST`` — the disk-sweep fence's HOST KEY: a
#:   hostname, NOT a credential.  The contained child must resolve the
#:   SAME host key the daemon resolved, or the fence's host match
#:   degrades to ``hostname -s`` inside the unit;
#: * ``DISK_SWEEP_FENCE_HOST_FACTS`` — the PATH of the host-facts FILE
#:   the fence resolves against: a filesystem path, NOT a credential.
#:   The two are an ATOMIC PAIR: the host key WITHOUT the facts file
#:   resolves the right key against the wrong facts (every candidate
#:   refused) and the facts file WITHOUT the key falls back to
#:   ``hostname -s``, which may not be the daemon's host.  Add BOTH or
#:   NEITHER;
#: * the two tracking stamps — the guard's OWN ownership stamps: the
#:   lane-aware P6 ownership check and the hardened tracking union both
#:   read them out of the child's ``/proc/<pid>/environ``.
#:
#: **THE CLASSIFICATION — WHY THE TWO FENCE NAMES MAY TRAVEL.**  Both
#: are NON-SECRET under the repo's own shared policy
#: (``daemon/services/env_key_policy.py``: the marker words are KEY /
#: TOKEN / SECRET / PASSWORD / CREDENTIAL / PRIVATE / PWD / AUTH, matched
#: case-insensitively as substrings of the upper-cased name — NEITHER
#: upper-cased name contains any of them).  A hostname and a
#: facts-file PATH are not credentials, so the world-readable
#: ``Environment=`` property carries nothing secret; the daemon's live
#: credentials still do not travel.
#:
#: NOTHING ELSE LEAVES THE DAEMON.  A variable that is not on this list
#: is not forwarded — not even when the tool's own child would have
#: received it (the contained execution is deliberately the narrower
#: environment).  The two fence names ARE on this list, so the claim
#: still holds: they leave as ALLOW-LISTED, NON-SECRET names, and
#: everything else still does not leave at all.
FORWARDED_ENV_NAMES: Tuple[str, ...] = (
    "PATH",
    "HOME",
    "LANG",
    "TMPDIR",
    "DISK_SWEEP_FENCE_HOST",
    "DISK_SWEEP_FENCE_HOST_FACTS",
)

#: The ownership stamp (the guard's P6 authorisation and the hardened
#: tracking union both read it).
TRACKING_ENV_BASH = "ENSEMBLE_BASH_TRACKING_ID"
TRACKING_ENV_PROC = "ENSEMBLE_PROC_TRACKING_ID"

#: The wrappers that may precede the real command token.  The tripwire
#: looks past them.
TRIPWIRE_TRANSPARENT_TOKENS = frozenset(
    {"sudo", "nohup", "time", "nice", "exec", "env", "command", "stdbuf"}
)

#: The tripwire's target — a command that mints its OWN scope would
#: leave the capped cgroup.
TRIPWIRE_TOKEN = "systemd-run"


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



# ── The capability ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ContainmentCapability:
    """The boot-time probe result — WHAT is missing, named."""

    available: bool
    reason: str = CAPABILITY_OK
    systemd_run_path: Optional[str] = None
    #: The payload's uid/gid.  ``-1`` ⇒ "resolve at use time"
    #: (``os.geteuid()`` / ``os.getegid()``).  **Never 0** — 0 is ROOT and
    #: the LEGACY system bus runs a payload as ROOT unless the uid is
    #: pinned (the user bus already runs as the caller and gets no pin).
    uid: int = -1
    gid: int = -1
    #: The bus the probe/unit was minted on (``user`` / ``system``), or ""
    #: when nothing was recorded.  The default is "" to MATCH
    #: :attr:`~daemon.services.ram_guard.platform.base.Capability.bus` (the
    #: pair is compared by :meth:`LinuxCgroupEnforcer._warn_on_probe_bus_staleness`)
    #: — a fabricated default would claim a manager the probe never touched.
    bus: str = ""

    def as_dict(self) -> Dict[str, object]:
        return {
            "available": bool(self.available),
            "reason": self.reason,
            "systemd_run_path": self.systemd_run_path,
            "uid": int(self.uid),
            "gid": int(self.gid),
            "bus": str(self.bus),
        }

    def describe(self, platform_name: str = "") -> str:
        """The refusal's capability line — the classification + the platform.

        The shape: ``<classification> (platform=<platform>)`` — e.g.
        ``authorization-denied (platform=Linux)`` or
        ``no memory enforcer for Darwin (macos-rlimit not implemented)``.

        **This is the SINGLE renderer of that shape** (fix cluster C2): the
        PLATFORM goes in the platform slot — never a host path (the old
        shape rendered ``(platform=/usr/bin/systemd-run)``, which broke the
        contract and leaked a filesystem detail into the envelope).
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


#: Latch: the legacy-system-bus warning is emitted ONCE per process.  It is
#: SHARED by both arms that can select the legacy bus — the explicit
#: ``BUS_SYSTEM`` one and the ``auto`` FALLBACK (user manager unreachable) —
#: because every per-read call site (``_resolve_bus`` runs at ~1 Hz per read)
#: would otherwise flood the log with the same consequence.
_LEGACY_BUS_WARNED = False


def _warn_legacy_bus_once(cause: str) -> None:
    """Log :data:`systemd_bus.LEGACY_SYSTEM_BUS_WARNING` once per process."""
    global _LEGACY_BUS_WARNED
    if _LEGACY_BUS_WARNED:
        return
    _LEGACY_BUS_WARNED = True
    logger.warning("%s (%s)", _st.LEGACY_SYSTEM_BUS_WARNING, cause)


#: The cause tails of the legacy-bus warning, ONE per arm.  The explicit
#: arm and the ``auto`` fallback are DIFFERENT facts (an operator pinned the
#: legacy path vs. the user manager could not be reached) — sharing one tail
#: mislabelled the pinned arm as an unreachable-manager fallback (B2).
LEGACY_BUS_CAUSE_EXPLICIT = "explicit bus=system"
LEGACY_BUS_CAUSE_AUTO_FALLBACK = "auto fallback: user manager unreachable"


def _resolve_bus(bus: Optional[str]) -> str:
    """The bus to use: an explicit one, else the resolved spawn bus.

    ``None`` → :func:`systemd_bus.resolve_spawn_bus`
    (``ENSEMBLE_TRANSIENT_BUS``: auto → the user manager when reachable).

    Neither legacy-bus arm is silent: an EXPLICIT ``BUS_SYSTEM`` and the
    ``auto`` FALLBACK both log the revocation consequence, through ONE
    shared latch (the per-read call sites would otherwise flood the log).
    Each arm logs its OWN cause tail: an explicit pin is not a fallback.
    An explicit ``BUS_USER`` needs no warning.
    """
    if bus == BUS_USER:
        return BUS_USER
    if bus == BUS_SYSTEM:
        _warn_legacy_bus_once(LEGACY_BUS_CAUSE_EXPLICIT)
        return BUS_SYSTEM
    # The decision (and its policy) stays single-sourced in systemd_bus;
    # warn here so the ONE latch covers the fallback arm too.
    resolved, _reason = _st.resolve_spawn_bus(warn=False)
    if resolved == BUS_SYSTEM:
        _warn_legacy_bus_once(LEGACY_BUS_CAUSE_AUTO_FALLBACK)
    return resolved


def _bus_and_env(
    bus: Optional[str],
    env: Optional[Dict[str, str]] = None,
    uid: Optional[int] = None,
) -> Tuple[str, Optional[Dict[str, str]]]:
    """``(resolved_bus, client_env)`` — the glue every bus-aware call needs.

    The bus resolves through :func:`_resolve_bus` (explicit value, else the
    spawn-bus policy); the client env is the caller's explicit one when
    given, else the bus-discovery env the systemd CLIENT needs
    (:func:`systemd_bus.client_env` — ``None`` on the system bus, where the
    daemon's own environment already reaches the manager).
    """
    resolved = _resolve_bus(bus)
    client_env = env if env is not None else _st.client_env(resolved, uid)
    return resolved, client_env


def _invoke_runner(
    runner,
    argv: Sequence[str],
    timeout: float,
    env: Optional[Dict[str, str]],
) -> "CommandResult":
    """Run ``argv`` through ``runner`` — passing ``env`` only when accepted.

    An injected runner (tests, overlays) usually has the historical
    ``(argv, timeout=…)`` signature and must keep working unchanged; the
    explicit bus env is only needed by the real systemd CLIENT.  The
    callable's own signature decides (a monkeypatched module-global ``run``
    is indistinguishable from an injected one by identity).
    """
    accepts_env = False
    try:
        accepts_env = "env" in inspect.signature(runner).parameters
    except (TypeError, ValueError):  # pragma: no cover — exotic callables
        accepts_env = False
    if accepts_env:
        return runner(argv, timeout=timeout, env=env)
    return runner(argv, timeout=timeout)


def probe_capability(
    *,
    proc_root: Path = Path("/proc"),
    runner=None,
    bus: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> ContainmentCapability:
    """Probe the transient-service capability ONCE at boot.

    The probe is a real transient unit with a trivial payload — the
    daemon MUST know whether the primary containment is available before
    it claims one.  A probe failure is a STATED capability reason, never
    a silent downgrade.

    **Which bus (2026-12-19).**  ``bus=None`` resolves through
    :func:`systemd_bus.resolve_spawn_bus`
    (``ENSEMBLE_TRANSIENT_BUS``: auto → user manager first).  On the USER
    bus the probe carries ``--user`` and NO ``--uid``/``--gid`` (the user
    manager already runs as this uid; ``--uid`` there fails 216/GROUP) and
    the client is given the two bus-discovery env vars explicitly (the
    daemon inherits no login session).
    """
    uid = os.geteuid()
    gid = os.getegid()
    resolved_bus, client_env = _bus_and_env(bus, env, uid)
    path = shutil.which("systemd-run")
    if path is None:
        return ContainmentCapability(
            available=False,
            reason=CAPABILITY_SYSTEMD_RUN_ABSENT,
            systemd_run_path=None,
            uid=uid,
            gid=gid,
            bus=resolved_bus,
        )
    if not os.access(path, os.X_OK):
        return ContainmentCapability(
            available=False,
            reason=CAPABILITY_SYSTEMD_RUN_NOT_EXECUTABLE,
            systemd_run_path=path,
            uid=uid,
            gid=gid,
            bus=resolved_bus,
        )
    probe_unit = f"{UNIT_PREFIX}probe-{os.getpid()}"
    argv = [path] + _st.bus_flag(resolved_bus) + [
        "--unit=" + probe_unit,
        "--wait",
        "--collect",
        "--quiet",
    ]
    if resolved_bus == BUS_SYSTEM:
        # The system bus runs a transient payload as ROOT unless pinned.
        # The USER manager rejects these flags (216/GROUP) — user units
        # already run as the invoking user.
        argv += [f"--uid={uid}", f"--gid={gid}"]
    argv += ["--", "/bin/true"]
    try:
        runner = runner or run
        completed = _invoke_runner(runner, argv, 15.0, client_env)
    except Exception as exc:  # noqa: BLE001 — the probe never raises out
        logger.debug(
            "ram-guard: capability probe runner raised %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        completed = None
    if completed is None:
        return ContainmentCapability(
            available=False,
            reason=CAPABILITY_SPAWN_FAILED,
            systemd_run_path=path,
            uid=uid,
            gid=gid,
            bus=resolved_bus,
        )
    if completed.returncode == 0:
        # The probe is NON-DESTRUCTIVE (a ``true`` payload) and leaves NO
        # unit behind: the probe unit is stopped + reset-failed here.
        try:
            cleanup_unit(probe_unit, runner=runner, bus=resolved_bus)
        except Exception:  # noqa: BLE001 — the cleanup never breaks the probe
            pass
        return ContainmentCapability(
            available=True,
            reason=CAPABILITY_OK,
            systemd_run_path=path,
            uid=uid,
            gid=gid,
            bus=resolved_bus,
        )
    classification = classify_spawn_failure(
        completed.stderr or "", completed.returncode
    )
    # The failed probe must not leak a unit either.
    try:
        cleanup_unit(probe_unit, runner=runner, bus=resolved_bus)
    except Exception:  # noqa: BLE001 — the cleanup never breaks the probe
        pass
    return ContainmentCapability(
        available=False,
        reason=classification,
        systemd_run_path=path,
        uid=uid,
        gid=gid,
        bus=resolved_bus,
    )


# ── The spawn path ──────────────────────────────────────────────────────────


def build_unit_name(tracking_id: str) -> str:
    """``ensemble-exec-<tracking_id>.service`` — the unit name ↔ record map."""
    safe = re.sub(r"[^A-Za-z0-9_.:-]", "-", str(tracking_id))
    if not safe or not safe[0].isalnum():
        safe = "x" + safe
    return f"{UNIT_PREFIX}{safe}{UNIT_SUFFIX}"


class UnenforcedDenyFence(RuntimeError):
    """``deny_unit_spawn`` was requested on a bus where the fence is NOT
    enforced (the rootless user manager) — refuse rather than arm an
    unenforced security control (W4, measured 2026-12-19)."""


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
    bus: str = BUS_USER,
) -> List[str]:
    """The ``systemd-run`` argv — the transient service that CONTAINS the execution.

    The shape is the daemon's proven upgrade-lane shape
    (``daemon/tools/upgrade_journal.py``'s ``build_service_argv``) with
    the containment properties added.

    **Bus (2026-12-19).**  ``bus=BUS_USER`` (the default) emits
    ``systemd-run --user`` and NO ``--uid``/``--gid``: the user manager
    already runs as this uid, and ``--uid``/``--gid`` on the user bus fail
    ``216/GROUP`` (the user manager refuses to switch identity).  The
    LEGACY system-bus shape keeps the pinned ``--uid``/``--gid`` (a system
    transient runs as ROOT otherwise) and is reachable only by passing
    ``bus=BUS_SYSTEM`` explicitly — the enforcer resolves it through
    ``ENSEMBLE_TRANSIENT_BUS`` and reports it loudly.
    """
    if uid is not None and int(uid) < 0:
        raise ValueError(
            "the payload uid is unresolved (-1) — refusing to build the unit"
        )
    if gid is not None and int(gid) < 0:
        raise ValueError(
            "the payload gid is unresolved (-1) — refusing to build the unit"
        )
    unit = build_unit_name(tracking_id)
    head: List[str] = [systemd_run_path]
    head.extend(_st.bus_flag(bus))
    head.append("--unit=" + unit)
    head.append("--wait")
    head.append("--pipe")
    head.append("--quiet")
    if bus == BUS_SYSTEM:
        head.append(f"--uid={os.geteuid() if uid is None else uid}")
        head.append(f"--gid={os.getegid() if gid is None else gid}")
    head.append("--property=MemoryMax=" + str(int(memory_max_bytes)))
    head.append("--property=MemorySwapMax=" + str(int(swap_max_bytes)))
    head.append("--property=OOMPolicy=stop")
    head.append("--property=KillMode=control-group")
    if deny_unit_spawn:
        # ── W4 (review cycle 1) — the fence is SYSTEM-BUS ONLY ──
        # The mount-ns property family (``InaccessiblePaths=``) is
        # ACCEPTED-but-NOT-ENFORCED on the ROOTLESS USER manager: a probe
        # on this host (2026-12-19) mints a user transient with
        # ``InaccessiblePaths=<dir>`` and its payload READS a file under
        # that dir (rc=0, contents returned).  On the SYSTEM manager the
        # same shape is enforced (probe P2, 2026-12-08: "Failed to connect
        # to bus: Permission denied").
        #
        # An unenforced security control must NEVER be silently accepted:
        # the deny+user combination FAILS CLOSED here (it propagates out of
        # ``arm`` as a spawn failure), with a message telling the operator
        # what to do.  The properties are emitted only on the system bus.
        if bus == BUS_USER:
            raise UnenforcedDenyFence(
                "exec_deny_unit_spawn is NOT enforceable on the user "
                "manager: the mount-ns property family "
                "(InaccessiblePaths=) is accepted but NOT enforced there "
                "(measured 2026-12-19 — a user transient read a file under "
                "the supposedly-inaccessible path). Refusing to arm an "
                "unenforced security control. Turn RAM_GUARD_EXEC_DENY_UNIT_"
                "SPAWN off on the user bus, or pin the legacy system bus "
                "(ENSEMBLE_TRANSIENT_BUS=system)."
            )
        # The system bus: BOTH sockets denied (probe P2).
        head.append("--property=InaccessiblePaths=-/run/dbus")
        resolved_uid = os.geteuid() if uid is None else int(uid)
        head.append(
            "--property=InaccessiblePaths=-/run/user/%d/bus" % int(resolved_uid)
        )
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
    # systemd keeps the payload as the unit's ExecStart and expands it BEFORE
    # the shell runs: the ONE shared escape (every `$` -> `$$`) is applied
    # HERE, exactly once, so the payload's shell sees the caller's bytes.
    head.extend(_st.escape_execstart_argv(str(item) for item in argv))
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
    #: The unit's reported ``LoadState`` (``loaded`` ⇒ its terminal fields
    #: are trustworthy; a transient reports ``not-found`` the moment it
    #: exits).
    load_state: str = ""
    #: The state READ faulted (``systemctl show`` exited non-zero) — the
    #: cause is then UNPROVABLE.  NOT set for a merely NOT-FOUND unit: a
    #: garbage-collected unit still reads rc=0 with ``LoadState=not-found``,
    #: and that shape only discards the unit's terminal fields (see
    #: :func:`read_unit_outcome`) with ``vanished=False``.
    vanished: bool = False
    error: str = ""

    @property
    def terminal_proven(self) -> bool:
        """Are the unit's OWN terminal fields (``Result`` / ExecMainStatus)
        trustworthy?  Only while the unit is LOADED — a not-found transient
        fabricates ``Result=success ExecMainStatus=0`` even for a non-zero
        payload (measured 2026-12-19)."""
        return self.load_state == "loaded"

    @property
    def proven_oom(self) -> bool:
        """Is the OOM cause PROVEN (not inferred from an exit code)?

        ``result`` is only ever populated by ``read_unit_outcome`` for a
        LOADED unit (a not-found unit's fabricated ``Result`` is discarded),
        so ``result == "oom-kill"`` already implies a trusted read.
        """
        return bool(self.oom_killed) or self.result == "oom-kill"


#: The sentinel for "nothing cached" — a cached MISS (``None``) is a
#: DIFFERENT answer from "not cached".
_CACHE_ABSENT = object()


# ── The NO-ControlGroup WARNING latch (C3) ─────────────────────────────────

#: The latch's HARD CAP — the number of units whose first miss is
#: remembered.
#:
#: **BOUNDED ON PURPOSE.**  The unit names are UNIQUE per execution
#: (``ensemble-exec-<tracking_id>.service``), so an unbounded set would
#: grow for the whole daemon lifetime — a leak of its own.  The latch is
#: a TRUE LRU: a re-latched unit is moved to the END (its
#: ``move_to_end``), and past the cap the LEAST RECENTLY LATCHED entry
#: is evicted — so a unit that keeps missing stays latched, and an
#: evicted unit may warn once more (its "first" warning is forgotten
#: with it).
NO_CONTROLGROUP_LATCH_MAX = 512

#: The latch itself — the units whose first NO-ControlGroup miss has
#: ALREADY been warned about.  It lives on the
#: :class:`ControlGroupCache` (the object that owns the per-unit
#: answers): the latch's scope is then the enforcer's — the daemon's
#: lifetime — and no state is shared between unrelated readers.
def _note_no_controlgroup(
    latch: "OrderedDict[str, bool]", unit: str
) -> bool:
    """Latch the NO-ControlGroup warning for ``unit`` in ``latch``.

    ``True`` ⇒ this is the FIRST occurrence for this unit ⇒ the caller
    logs it at WARNING.  ``False`` ⇒ the unit has already been warned
    about ⇒ the caller logs it at DEBUG (one line per unit, never one
    per second — the lingering-unit volume that dominated the daemon's
    WARNING stream).

    The latch is BOUNDED (``NO_CONTROLGROUP_LATCH_MAX``) — see the
    constant's docstring for why an unbounded set is not acceptable.
    """
    key = str(unit)
    if key in latch:
        latch.move_to_end(key)
        return False
    latch[key] = True
    while len(latch) > NO_CONTROLGROUP_LATCH_MAX:
        latch.popitem(last=False)
    return True


class ControlGroupCache:
    """The unit → cgroup-path cache (fix cluster G, M2).

    **The ``ControlGroup`` read is a FORKED ``systemctl show``** (~10 ms)
    and it sat on the 1 Hz hot path — once per RECORD per tick, with NO
    cache — and BOTH miss paths logged at ERROR, so a garbage-collected
    unit lingering in the registry produced ONE ERROR PER SECOND PER
    RECORD.

    The enforcer OWNS this mapping.  One tick-interval TTL turns the
    steady state into ONE read per unit per tick, and a MISS is cached
    too — so a lingering record cannot produce a log line per second.  A
    miss is logged at WARNING (it is a fact about a vanished unit, not a
    fault) and COUNTED.
    """

    def __init__(self, *, ttl_seconds: float = 1.0, clock=time.monotonic) -> None:
        self._ttl = max(0.0, float(ttl_seconds))
        self._clock = clock
        self._entries: Dict[tuple, tuple] = {}
        #: The forked reads this cache has caused.
        self.reads = 0
        #: The reads served from the cache.
        self.hits = 0
        #: The reads whose answer was "the cgroup path is UNKNOWN".
        self.misses = 0
        #: The NO-ControlGroup WARNING latch (C3) — the units whose first
        #: miss has ALREADY been warned about.  It lives HERE, on the
        #: object that owns the per-unit answers: the latch's scope is
        #: then the enforcer's (the daemon's lifetime), and no state is
        #: shared between unrelated readers.
        self._no_controlgroup_warned: "OrderedDict[str, bool]" = OrderedDict()

    def note_no_controlgroup(self, unit: str) -> bool:
        """Latch the NO-ControlGroup warning for ``unit`` (C3).

        ``True`` ⇒ this is the FIRST occurrence for this unit ⇒ the
        caller logs it at WARNING.  ``False`` ⇒ the unit has already been
        warned about ⇒ the caller logs it at DEBUG (one line per unit,
        never one per second — the lingering-unit volume that dominated
        the daemon's WARNING stream).

        The latch is BOUNDED (``NO_CONTROLGROUP_LATCH_MAX``) — see the
        constant's docstring for why an unbounded set is not acceptable.
        """
        return _note_no_controlgroup(self._no_controlgroup_warned, unit)

    def get(self, key: tuple):
        """The cached answer for ``key`` (``_CACHE_ABSENT`` ⇒ not cached).

        **ONE stored shape (the merged design's contract):** the value is
        ALWAYS a ``_CachedRead`` — the unit's ``UnitState`` AND the
        derived cgroup path — because ``_cgroup_dir_for`` is the cache's
        ONLY writer.  A reader can therefore never see a PARTIAL entry
        (a state without its path), which is what made the merged design
        answer "the cgroup path is UNKNOWN" for a unit whose cgroup was
        there.
        """
        entry = self._entries.get(key)
        if entry is None:
            return _CACHE_ABSENT
        expires_at, value = entry
        if self._clock() >= expires_at:
            return _CACHE_ABSENT
        return value

    def put(self, key: tuple, value: "_CachedRead") -> None:
        """Cache the answer (a MISS is cached too)."""
        self._entries[key] = (self._clock() + self._ttl, value)

    def stats(self) -> Dict[str, int]:
        """The cache's counters."""
        return {"reads": self.reads, "hits": self.hits, "misses": self.misses}



@dataclass(frozen=True)
class UnitState:
    """The unit's OWN state — the ONE read the guard's reader consumes.

    **ONE ``systemctl show`` carries all of it** (``ControlGroup``,
    ``ActiveState``, ``SubState``, ``LoadState``, ``Result``) ⇒ no TOCTOU
    window between two reads and no extra fork on the 1 Hz path.
    """

    unit: str = ""
    #: the RAW reported cgroup path ("" when the unit reports none — the
    #: shape a vanished unit reports: ``ControlGroup=`` empty).
    control_group: str = ""
    active_state: str = ""
    sub_state: str = ""
    load_state: str = ""
    result: str = ""
    #: the read FAILED (rc != 0) ⇒ the state is UNKNOWN.
    read_failed: bool = False
    #: the read's return code (0 = the read succeeded).
    returncode: int = 0


@dataclass(frozen=True)
class _CachedRead:
    """The cached answer of the ONE unit read.

    Both consumers read it: ``_cgroup_dir_for`` (the derived path) and the
    guard's unit-state reader (the state) ⇒ ONE fork per unit per tick.
    """

    state: Optional[UnitState]
    path: Optional[Path]


#: The properties the ONE read carries.
UNIT_STATE_PROPERTIES = (
    "ControlGroup",
    "ActiveState",
    "SubState",
    "LoadState",
    "Result",
)


def _read_unit_state(
    unit: str,
    cgroup_root: Path,
    runner=None,
    cache=None,
    *,
    bus: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> UnitState:
    """ONE ``systemctl show`` — the unit's own state, cached by the caller.

    **THE CONTRACT (one, not two): the read NEVER returns ``None``.**  A
    failed read (rc != 0) is returned as ``UnitState(read_failed=True,
    returncode=<rc>)`` — the failure rides IN THE VALUE, so no caller has
    to tell "the read failed" apart from "the unit reported no cgroup" by
    inspecting a ``None``.  Each consumer then decides what UNKNOWN
    means: ``LinuxCgroupEnforcer.unit_state`` maps a failed read to
    ``None`` (the guard's UNKNOWN — never "gone"), and ``_cgroup_dir_for``
    maps it to its first "the cgroup path is UNKNOWN" branch.

    The read is cached by the CALLER's cache ⇒ the steady state is ONE
    fork per unit per tick.

    ``cgroup_root`` and ``cache`` are accepted for CALL-SITE symmetry with
    ``_cgroup_dir_for`` (the caller owns the cache; the PATH resolution owns
    the root) — they are UNUSED here and deliberately kept to avoid churn at
    every call site.
    """
    runner = runner or run
    resolved_bus, client_env = _bus_and_env(bus, env)
    argv = _st.systemctl_argv(resolved_bus, "show", str(unit))
    for prop in UNIT_STATE_PROPERTIES:
        argv.extend(["-p", prop])
    completed = _invoke_runner(runner, argv, 10.0, client_env)
    if completed.returncode != 0:
        return UnitState(
            unit=str(unit), read_failed=True, returncode=int(completed.returncode)
        )
    values: Dict[str, str] = {}
    for line in (completed.stdout or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if "=" in stripped:
            key, _, value = stripped.partition("=")
            values[key.strip()] = value.strip()
        elif not values:
            # a BARE value (the ``--value`` shape) ⇒ the ControlGroup
            values["ControlGroup"] = stripped
    return UnitState(
        unit=str(unit),
        control_group=values.get("ControlGroup", ""),
        active_state=values.get("ActiveState", ""),
        sub_state=values.get("SubState", ""),
        load_state=values.get("LoadState", ""),
        result=values.get("Result", ""),
    )


def _cgroup_dir_for(
    unit: str,
    cgroup_root: Path,
    runner=None,
    cache=None,
    *,
    bus: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> Optional[Path]:
    """The unit's cgroup directory — **READ** from the unit, never derived.

    **Fix cluster F1 (C).**  The path used to be DERIVED
    (``/system.slice/<unit>``) and a miss returned ``None`` SILENTLY —
    so a future ``--slice``, a renamed cgroup, or (as cluster E found) a
    mis-derived name made ``unit_alive`` report "gone" and the
    reservation was released while the payload ran.  The unit's OWN
    ``ControlGroup`` property is the authority, and every miss or
    fallback is now an ERROR — never silent.
    """
    key = (str(unit), str(cgroup_root))
    if cache is not None:
        cached = cache.get(key)
        if cached is not _CACHE_ABSENT:
            cache.hits += 1
            # The cache's SINGLE writer is THIS function ⇒ the entry is
            # always a ``_CachedRead`` (the state AND the path).
            if isinstance(cached, _CachedRead):
                return cached.path
            # N10 (review): an UNKNOWN cache shape must NEVER answer "no path"
            # — ``None`` reads as "not alive" downstream, which is exactly the
            # fail-open shape this review is about (a release while the payload
            # runs).  The single typed writer makes this unreachable, so the
            # conservative answer is to FAIL LOUDLY: the ``_unit_alive``
            # wrapper treats an exception as ALIVE (the reservation is kept).
            raise TypeError(
                "ram-guard: unknown ControlGroup cache entry shape "
                f"({type(cached).__name__}) — refusing to answer 'no path'"
            )
        cache.reads += 1
    state = _read_unit_state(
        unit, cgroup_root, runner=runner, bus=bus, env=env
    )
    if state.read_failed:
        # A MISS is a WARNING, not an ERROR (fix cluster G, M2): a unit
        # that was garbage collected is a FACT, not a fault — and at ERROR
        # it produced one line per second per record.
        logger.warning(
            "ram-guard: could not read the ControlGroup of %s (rc=%d) — the "
            "cgroup path is UNKNOWN; the unit is treated as NOT alive",
            unit,
            state.returncode,
        )
        if cache is not None:
            cache.misses += 1
            cache.put(key, _CachedRead(state=None, path=None))
        return None
    raw = state.control_group
    if not raw or raw == "/":
        # ── C3 — the WARNING is LATCHED per unit ──
        # The first miss for this unit is a WARNING (the operator sees
        # it once); every later miss is a DEBUG line (the unit's cgroup
        # path is still UNKNOWN — a fact, not a new fault).  Without the
        # latch a lingering unit produced ONE WARNING PER SECOND (the
        # daemon's WARNING volume was dominated by this one line).
        #
        # The latch lives on the CACHE (the enforcer's) — a reader with
        # no cache has no latch (and no per-tick re-read to dampen).
        latched = cache.note_no_controlgroup(unit) if cache is not None else True
        if latched:
            logger.warning(
                "ram-guard: the unit %s reports NO ControlGroup — the cgroup path "
                "is UNKNOWN (the unit may have vanished)",
                unit,
            )
        else:
            logger.debug(
                "ram-guard: the unit %s still reports NO ControlGroup — the "
                "cgroup path is UNKNOWN (already warned about)",
                unit,
            )
        if cache is not None:
            cache.misses += 1
            cache.put(key, _CachedRead(state=state, path=None))
        return None
    candidate = Path(cgroup_root) / raw.lstrip("/")
    if not candidate.is_dir():
        logger.warning(
            "ram-guard: the ControlGroup of %s (%s) does not exist under %s — "
            "the cgroup path is UNKNOWN",
            unit,
            raw,
            cgroup_root,
        )
        if cache is not None:
            cache.misses += 1
            cache.put(key, _CachedRead(state=state, path=None))
        return None
    if cache is not None:
        cache.put(key, _CachedRead(state=state, path=candidate))
    return candidate


def read_unit_outcome(
    unit: str,
    *,
    cgroup_root: Path = Path("/sys/fs/cgroup"),
    runner=None,
    bus: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> UnitOutcome:
    """Read the unit's terminal state BEFORE it is garbage-collected.

    The OOM cause is read from TWO independent sources — the unit's
    ``Result`` (``oom-kill``) and the cgroup's ``memory.events``
    (``oom_kill <N>``) — so the envelope's cause is PROVEN, not inferred
    from an exit code.  A unit whose state read FAULTS (rc≠0) yields
    ``vanished=True`` ⇒ the cause is UNPROVABLE and the caller must
    publish the unattributed-kill envelope.  A NOT-FOUND unit is not a
    fault: it reads rc=0, its terminal fields are discarded (never a
    phantom success) and ``vanished`` stays ``False``.
    """
    runner = runner or run
    resolved_bus, client_env = _bus_and_env(bus, env)
    completed = _invoke_runner(
        runner,
        _st.systemctl_argv(resolved_bus, "show", unit) + [
            "-p",
            "Result",
            "-p",
            "ExecMainCode",
            "-p",
            "ExecMainStatus",
            # ── fix cluster C2 ──
            # On systemd 255 ``systemctl show <not-found>.service`` returns
            # rc=0 with ``LoadState=not-found`` — so a GARBAGE-COLLECTED
            # unit read as a phantom success (Result=""), and
            # ``classify()`` (which checks ``vanished`` FIRST) published
            # ``killed:sigkill-unattributed`` for a proven-0 run.
            "-p",
            "LoadState",
        ],
        10.0,
        client_env,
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
    # ── Terminal classification is gated on ``LoadState == "loaded"`` ──
    # (B2, review cycle 1; probe re-run 2026-12-19).
    #
    # A transient unit on the user manager reports ``LoadState=not-found``
    # as soon as it EXITS, and that shape FABRICATES a terminal result: a
    # ``--collect`` unit whose payload exited **7** read back
    # ``LoadState=not-found Result=success ExecMainStatus=0`` (the exact
    # shape was reproduced on this host; see the review brief).  ``Result``
    # is therefore NOT a discriminator for "the terminal state is
    # observable": it is trustworthy ONLY while the unit is LOADED.  For
    # EVERY not-found / unloaded shape the unit's own terminal fields are
    # discarded (never a phantom success), and the caller's observed
    # CLIENT exit code is the authority — ``classify`` reads it.
    load_state = fields.get("LoadState", "").strip()
    terminal_proven = load_state == "loaded"
    result = fields.get("Result", "").strip() if terminal_proven else ""
    status: Optional[int] = None
    if terminal_proven and fields.get("ExecMainStatus", "").lstrip("-").isdigit():
        status = int(fields["ExecMainStatus"])

    oom_killed = result == "oom-kill"
    peak: Optional[int] = None
    # W1 (review cycle 1): thread the injected ``runner`` so the nested
    # cgroup-path read never falls back to the module-global ``run``.  The
    # tests inject a runner and assert BOTH calls reach it.
    cgroup = _cgroup_dir_for(
        unit, cgroup_root, runner=runner, bus=resolved_bus, env=client_env
    )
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
        load_state=load_state,
        vanished=False,
    )


def kill_unit(
    unit: str,
    *,
    signal: str = "KILL",
    runner=None,
    bus: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> bool:
    """``systemctl [--user] kill`` the UNIT — the payload, not the client.

    The unit lives on the manager that minted it: the USER manager by
    default (``bus=None`` resolves through ``ENSEMBLE_TRANSIENT_BUS``),
    the legacy SYSTEM manager only when explicitly selected.
    """
    runner = runner or run
    resolved_bus, client_env = _bus_and_env(bus, env)
    completed = _invoke_runner(
        runner,
        _st.systemctl_argv(resolved_bus, "kill", "--signal=" + signal, unit),
        15.0,
        client_env,
    )
    return completed.returncode == 0


#: How much of a failing client's stderr is kept in a report.
STDERR_TAIL_CHARS = 200


def _stderr_tail(text: Optional[str], limit: int = STDERR_TAIL_CHARS) -> str:
    """One line, at most ``limit`` chars of a client's stderr ("" when none)."""
    collapsed = " ".join(str(text or "").split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 3] + "..."


@dataclass(frozen=True)
class StopOutcome:
    """The stop's real answer: success, the client's rc, and its stderr tail.

    ``ok`` is True for rc=0 AND for the "already gone" no-op (see
    :func:`_stop_ok`); ``returncode`` / ``stderr`` are the raw client answer
    so a FAILURE can be reported with its evidence instead of a bare
    "stop returned failure".
    """

    ok: bool
    returncode: int = 0
    stderr: str = ""

    def describe(self) -> str:
        """The failure's short evidence line ("" when ``ok``)."""
        if self.ok:
            return ""
        line = "stop failed rc=%d" % int(self.returncode)
        if self.stderr:
            line += " stderr=%r" % self.stderr
        return line


def _stop_ok(completed: "CommandResult") -> bool:
    """Did the stop SUCCEED?  rc=0, or the unit was already gone.

    The user manager runs with ``--collect``-style garbage collection, so a
    unit listed a moment ago can be removed before the stop lands: the
    client then answers rc=5 with "Unit … not loaded."  That is a NO-OP on
    an already-stopped unit, not a boot-time failure.
    """
    if completed.returncode == 0:
        return True
    text = (completed.stderr or "").lower()
    return completed.returncode == 5 and "not loaded" in text


def _stop_unit_outcome(
    unit: str, *, runner, bus: str, env: Optional[Dict[str, str]]
) -> StopOutcome:
    completed = _invoke_runner(
        runner,
        _st.systemctl_argv(bus, "stop", unit),
        20.0,
        env,
    )
    return StopOutcome(
        ok=_stop_ok(completed),
        returncode=int(completed.returncode),
        stderr=_stderr_tail(completed.stderr),
    )


def stop_unit(
    unit: str,
    *,
    runner=None,
    bus: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> bool:
    """``systemctl [--user] stop`` the unit — the graceful sibling of the kill.

    ``True`` when the unit is stopped: rc=0, or the already-gone no-op
    (rc=5 "not loaded", see :func:`_stop_ok`).  :func:`_stop_unit_outcome`
    carries the rc/stderr evidence for callers that report failures.
    """
    runner = runner or run
    resolved_bus, client_env = _bus_and_env(bus, env)
    return _stop_unit_outcome(
        unit, runner=runner, bus=resolved_bus, env=client_env
    ).ok


def cleanup_unit(
    unit: str,
    *,
    runner=None,
    bus: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> bool:
    """Clean the unit up so no unit rows leak: stop + ``reset-failed``.

    **Returns the STOP CONFIRMATION (C1):** ``True`` iff
    ``systemctl stop`` succeeded — i.e. the unit was STOPPED, so the
    payload that lived in its cgroup is gone and the caller may retire
    the execution's reservation.  The stop's return code was previously
    DISCARDED (the ``reset-failed``'s return code was returned instead),
    so NO caller could tell whether the unit had actually stopped.

    The stop now runs through the INJECTED ``runner`` (it used to
    ignore it and always shell out to the module-global ``run``): the
    production path is unchanged (``runner`` is ``run`` there), and the
    test path stops hitting the host's real ``systemctl``.

    ``bus`` selects the manager (default: the resolved spawn bus — the
    user manager).  The ``--user`` flag is prepended on the user bus.
    """
    runner = runner or run
    resolved_bus, client_env = _bus_and_env(bus, env)
    return _cleanup_unit_outcome(
        unit, runner=runner, bus=resolved_bus, env=client_env
    ).ok


def _cleanup_unit_outcome(
    unit: str, *, runner, bus: str, env: Optional[Dict[str, str]]
) -> StopOutcome:
    """The stop + ``reset-failed`` pair, keeping the stop's evidence."""
    outcome = _stop_unit_outcome(unit, runner=runner, bus=bus, env=env)
    _invoke_runner(
        runner,
        _st.systemctl_argv(bus, "reset-failed", unit),
        10.0,
        env,
    )
    return outcome


class UnitListError(RuntimeError):
    """The manager's ``list-units`` FAILED (rc != 0) — the list is UNKNOWN.

    W3 (review cycle 1): ``list_exec_units`` used to return ``[]`` on a
    non-zero rc (and ``run()`` never raises), so an unreachable manager
    produced zero units AND zero errors — the exact silent shape the boot
    sweep's "a legacy-bus failure is REPORTED, never silent" promise
    forbids.  The typed error carries the bus + rc + a stderr tail so the
    sweep records ``"{bus}: list-units: rc={rc} stderr=…"``.
    """

    def __init__(self, bus: str, returncode: int, stderr_tail: str = "") -> None:
        self.bus = bus
        self.returncode = int(returncode)
        #: The client's own complaint (one line, <= STDERR_TAIL_CHARS) so a
        #: failure is diagnosable from the boot log alone.
        self.stderr_tail = stderr_tail
        message = f"{bus}: list-units: rc={self.returncode}"
        if stderr_tail:
            message += f" stderr={stderr_tail!r}"
        super().__init__(message)


def list_exec_units(
    *,
    prefix: str = UNIT_PREFIX,
    runner=None,
    bus: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> List[str]:
    """The lingering ``ensemble-exec-*.service`` units — the boot sweep's selector.

    ``bus`` selects the manager this list comes from (default: the
    resolved spawn bus — the user manager).  The boot sweep walks BOTH
    managers (see :func:`boot_sweep`): units minted by a pre-migration
    daemon live on the legacy SYSTEM manager.

    Raises :class:`UnitListError` when the manager answers with a non-zero
    rc — a failed list is an ERROR the caller must surface, never a silent
    empty list (W3).
    """
    runner = runner or run
    resolved_bus, client_env = _bus_and_env(bus, env)
    completed = _invoke_runner(
        runner,
        _st.systemctl_argv(
            resolved_bus,
            "list-units",
            "--type=service",
            "--all",
            "--plain",
            "--no-legend",
        ),
        20.0,
        client_env,
    )
    if completed.returncode != 0:
        # W3 — a failure is REPORTED (typed), never an empty list.  The
        # caller (the boot sweep) records "{bus}: list-units: rc={rc}" and
        # keeps the units CAPPED (a leak, not a safety hole).
        logger.warning(
            "ram-guard: list-units on bus=%s FAILED (rc=%d) — the unit list "
            "is UNKNOWN, not empty",
            resolved_bus,
            int(completed.returncode),
        )
        raise UnitListError(
            resolved_bus,
            int(completed.returncode),
            _stderr_tail(completed.stderr),
        )
    units: List[str] = []
    for line in (completed.stdout or "").splitlines():
        name = line.split()[0] if line.split() else ""
        if name.startswith(prefix):
            units.append(name)
    return units


#: The BOOT SWEEP's cap — the number of lingering units ONE boot will
#: stop.  Each stop has a 20 s timeout, so an unbounded sweep after a
#: crash that left TERM-ignoring orphans is a Boot-SLO exposure (fix
#: cluster C2).  The remainder is REPORTED, never silently kept.
BOOT_SWEEP_MAX_UNITS = 32


def boot_sweep(
    *,
    prefix: str = UNIT_PREFIX,
    runner=None,
    max_units: int = BOOT_SWEEP_MAX_UNITS,
    buses: Optional[Sequence[str]] = None,
    user_manager_probe: Optional[Callable[[], bool]] = None,
) -> Tuple[int, List[str]]:
    """Stop + clean every lingering exec unit from a previous daemon life.

    Their consumer (the previous daemon) is gone, so a surviving unit is
    an ORPHAN that still holds a ``MemoryMax`` reservation against the
    host.  Returns ``(stopped_count, errors)``; a non-empty ``errors``
    list is an ERROR the caller must surface (never silent).

    **BOUNDED (fix cluster C2):** at most ``max_units`` units are stopped
    per boot (across ALL swept buses); the units beyond the cap are
    reported as an ERROR (they remain CAPPED — a leak, not a safety hole)
    instead of extending the boot by 20 s each.

    **BOTH MANAGERS (2026-12-19 transition safety).**  New units are
    minted on the USER manager, but a unit left by a PRE-migration daemon
    lives on the legacy SYSTEM manager and must still be swept.  The
    sweep therefore walks ``buses`` — default: BOTH managers, USER leg
    first, unconditionally (the resolved spawn bus is consulted only for its
    latched warning; it does not reorder the sweep), so an explicit
    ``ENSEMBLE_TRANSIENT_BUS=system`` still sweeps the user leg.  A
    legacy-bus failure (e.g. the polkit grant already revoked) is REPORTED
    in ``errors``, never silent — the units stay capped, which is a leak,
    not a safety hole.

    **NO USER MANAGER ⇒ NO USER LEG (C2-W5).**  A root daemon, or a
    daemon whose uid has no login session and no ``Linger=yes``, has no
    ``/run/user/<uid>/bus``; ``systemctl --user`` then answers rc=1 EVERY
    boot, which used to surface as a false ``[RamGuard] boot sweep FAILED
    for 1 unit(s)`` ERROR on a perfectly healthy host.  With no manager
    there can be ZERO user-bus units, so the leg is SKIPPED with an INFO
    line — not an error, and deliberately NOT a debug line: a boot race
    with the user manager must stay observable in the normal journal
    rather than be near-invisible.  The system leg is untouched (a
    system-manager failure is still REPORTED).
    """
    # Production-default runner (2026-12-20): the real caller
    # (daemon/api.py _ram_boot_sweep) invokes boot_sweep() with no runner,
    # so `runner` arrives as None.  Every sibling entry point normalizes
    # `runner = runner or run` before use; boot_sweep historically did NOT,
    # which let None reach _cleanup_unit_outcome -> _stop_unit_outcome ->
    # _invoke_runner(None, ...) where inspect.signature(None) raises
    # TypeError (caught internally) and then `runner(argv, ...)` raises
    # TypeError: 'NoneType' object is not callable — surfaced as
    # "user:ensemble-exec-...service: TypeError" in the boot error list.
    # Normalize once here, matching the sibling entry points.
    runner = runner or run
    if buses is None:
        # Transition safety (2026-12-19): sweep BOTH managers
        # UNCONDITIONALLY, USER leg FIRST.  The resolved spawn bus is
        # consulted (for its warning) but does NOT get the front slot:
        # an explicit ``ENSEMBLE_TRANSIENT_BUS=system`` must still sweep
        # the user leg, and the user leg is the cheap one to check first
        # (it is skipped outright when no user manager exists, C2-W5).
        # A failed leg is REPORTED (W3), never silent.
        _resolve_bus(None)  # latched legacy-bus warning; does not reorder
        buses = [BUS_USER, BUS_SYSTEM]
    ordered: List[str] = []
    for bus in buses:
        if bus not in ordered:
            ordered.append(bus)

    probe = user_manager_probe or _st.user_manager_available
    stopped = 0
    errors: List[str] = []
    remaining = int(max_units) if max_units is not None else None
    for bus in ordered:
        if bus == BUS_USER:
            # C2-W5 — no user manager ⇒ no user-bus units exist.  Skipping is
            # the CORRECT answer; treating the unreachable manager as a
            # failure produced a boot-time ERROR on every root / no-Linger
            # host.  A probe that itself raises is treated as "available" so
            # a broken probe can never SILENCE a real sweep failure.
            try:
                user_bus_present = bool(probe())
            except Exception:  # noqa: BLE001 — the sweep never raises here
                user_bus_present = True
            if not user_bus_present:
                # C3 (review cycle 3): INFO, not DEBUG — a boot race with the
                # user manager is otherwise near-invisible (the skip is the
                # CORRECT answer for a root/no-Linger host, but it must be
                # observable in the normal journal).
                logger.info(
                    "ram-guard: boot sweep skipping the USER leg — no user "
                    "manager socket at %s (no login session, no "
                    "Linger=yes): zero user-bus units can exist, nothing to "
                    "sweep, NOT an error",
                    _st.user_bus_path(),
                )
                continue
        try:
            units = list_exec_units(prefix=prefix, runner=runner, bus=bus)
        except UnitListError as exc:
            # W3 — a non-zero list rc is REPORTED with its rc (an
            # unreachable manager is not "zero units").
            errors.append(str(exc))
            continue
        except Exception as exc:  # noqa: BLE001 — the sweep never raises
            errors.append(f"{bus}: list-units: {type(exc).__name__}")
            continue
        if units:
            logger.info(
                "ram-guard: boot sweep found %d lingering exec unit(s) on bus=%s",
                len(units),
                bus,
            )
        if remaining is not None and len(units) > remaining:
            errors.append(
                "boot sweep cap reached on bus=%s: %d lingering unit(s) "
                "beyond the remaining cap of %d were NOT stopped this boot"
                % (bus, len(units) - remaining, remaining)
            )
            units = units[:remaining]
        leg_bus, leg_env = _bus_and_env(bus, None)
        for unit in units:
            try:
                outcome = _cleanup_unit_outcome(
                    unit, runner=runner, bus=leg_bus, env=leg_env
                )
            except Exception as exc:  # noqa: BLE001 — the sweep never raises
                errors.append(f"{bus}:{unit}: {type(exc).__name__}")
            else:
                # The stop's CONFIRMATION decides: a failure (e.g.
                # ``systemctl stop`` rc=1 "Interactive authentication
                # required." once the polkit grant is revoked) is never a
                # counted stop (D1) and is reported WITH its rc + stderr;
                # the already-gone no-op (rc=5 "not loaded", the user
                # manager's GC race) counts as stopped.
                if outcome.ok:
                    stopped += 1
                else:
                    errors.append(f"{bus}:{unit}: {outcome.describe()}")
        if remaining is not None:
            remaining -= len(units)
    return stopped, errors


# ── The subprocess helper (injectable for the tests) ────────────────────────


@dataclass(frozen=True)
class CommandResult:
    """The bounded subprocess result."""

    returncode: int
    stdout: str = ""
    stderr: str = ""


def run(
    argv: Sequence[str],
    *,
    timeout: float = 15.0,
    env: Optional[Dict[str, str]] = None,
) -> CommandResult:
    """A bounded subprocess run — no shell, no accidental env inheritance.

    ``env=None`` inherits the daemon's own environment (the historical
    shape, used for the legacy system bus).  The USER-bus path passes an
    EXPLICIT env carrying ``XDG_RUNTIME_DIR`` + ``DBUS_SESSION_BUS_ADDRESS``
    — without them ``systemd-run --user``/``systemctl --user`` cannot find
    the user bus from a daemon that has no login session.
    """
    try:
        completed = subprocess.run(  # noqa: S603 — a fixed argv, no shell
            list(argv),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
            env=env,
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
        cgroup_cache_ttl_seconds: float = 1.0,
        bus: Optional[str] = None,
    ) -> None:
        self._swap_max_bytes = int(swap_max_bytes or 0)
        self._deny_unit_spawn = bool(deny_unit_spawn)
        self._cgroup_root = Path(cgroup_root)
        #: The manager this enforcer mints on / reads from.  An explicit
        #: ``bus=`` (operator pin) is honoured verbatim; ``None`` resolves
        #: PER SPAWN through ``ENSEMBLE_TRANSIENT_BUS`` (auto → the user
        #: manager) — never frozen at first use, so the enforcer can follow
        #: the host.  The bus resolved at spawn rides the handle
        #: (``metadata["bus"]``): each execution is single-bus.
        self._bus = bus
        self._capability: Optional[ContainmentCapability] = None
        #: Review cycle-2 fold-in: the probe/second-spawn bus-disagreement
        #: warning is emitted ONCE per enforcer (see
        #: :meth:`_warn_on_probe_bus_staleness`).
        self._bus_mismatch_warned = False
        #: The legacy-handle bus-fallback INFO latch: the units whose
        #: missing-bus fallback has ALREADY been logged.  ``_handle_bus``
        #: runs at ~1 Hz per unit from the read/kill/classify paths, so an
        #: unlatched INFO here is ~8.6k lines/day for one pre-migration
        #: handle.  Bounded by the same LRU cap as the NO-ControlGroup
        #: latch (``_note_no_controlgroup`` is the generic once-per-unit
        #: helper; unit names are unique per execution).
        self._bus_fallback_noted: "OrderedDict[str, bool]" = OrderedDict()
        # The unit → cgroup-path cache (fix cluster G, M2).  One tick
        # interval: the steady state is ONE forked `systemctl show` per
        # unit per tick, not one per record per tick.
        self._cgroup_cache = ControlGroupCache(
            ttl_seconds=float(cgroup_cache_ttl_seconds)
        )

    def _bus_value(self) -> str:
        """The bus for a NEW spawn: the explicit enforcer bus, else resolved.

        **W2 (review cycle 1).**  A daemon that boots BEFORE
        ``/run/user/<uid>/bus`` exists would otherwise freeze this
        generation onto the legacy system bus (auto → system, one warning)
        for its whole lifetime.  The resolution is therefore PER SPAWN: an
        explicit ``bus=`` (operator pin) is honoured; otherwise the bus is
        re-resolved on every call.  Each EXECUTION stays single-bus — the
        resolved bus is carried on the handle (``metadata["bus"]``) and all
        of that execution's reads/kills use it.
        """
        if self._bus is not None:
            return self._bus
        return _resolve_bus(None)

    def _handle_bus(self, handle: ArmedExecution) -> str:
        """The bus the EXECUTION behind ``handle`` was minted on.

        Resolution order (B1):

        1. the handle's ``metadata["bus"]`` — what :meth:`arm` records, so
           a per-spawn bus resolution can never make a read disagree with
           the minting bus;
        2. the bus DERIVED from ``metadata["unit_cgroup_path"]`` (the
           record's last observed cgroup path) via
           :func:`bus_from_cgroup_path` — a synthetic handle built from a
           ``SpawnRecord`` carries no metadata bus, but its record does
           remember where the unit was seen: a unit minted on the SYSTEM
           manager during the pre-user-manager boot window must still be
           read/killed on SYSTEM after the live resolution flips to USER;
        3. the enforcer's current/spawn bus (the live fallback).

        Only step 3 is a GUESS, and its INFO line says so.
        """
        metadata = getattr(handle, "metadata", None) or {}
        bus = metadata.get("bus")
        if bus in (BUS_USER, BUS_SYSTEM):
            return bus
        recorded = metadata.get("unit_cgroup_path")
        if recorded:
            derived = bus_from_cgroup_path(str(recorded))
            if derived is not None:
                return derived
        # No bus on the handle AND no recognisable record path: the
        # fallback is a FACT worth one INFO line (a wrong guess would
        # misroute the read/kill to the other manager) — not DEBUG
        # (invisible) and not WARNING (a missing bus is not a fault).
        # ONCE per unit: this runs at ~1 Hz per unit from the
        # read/kill/classify paths, so an unlatched line would flood.
        current = self._bus_value()
        if _note_no_controlgroup(
            self._bus_fallback_noted, handle.unit or ""
        ):
            logger.info(
                "ram-guard: the handle for unit=%s carries no bus on the "
                "handle or record — assuming the current bus=%s "
                "(logged once per unit)",
                getattr(handle, "unit", ""),
                current,
            )
        return current

    # ── The capability ─────────────────────────────────────────────────────

    def probe(self) -> Capability:
        """Probe the transient-service capability ONCE.

        The answer RECORDS the bus it was measured on (``Capability.bus``) so
        a later spawn on a different bus can be SEEN (see
        :meth:`_warn_on_probe_bus_staleness`).
        """
        if self._capability is None:
            self._capability = probe_capability(bus=self._bus_value())
        reason = self._capability.reason
        probe_bus = self._capability.bus or ""
        if self._capability.available:
            return Capability(available=True, reason=reason, bus=probe_bus)
        # ``describe()`` is the SINGLE renderer of the capability line.
        # The PLATFORM goes in ``detail`` — never a host path: the old
        # shape put ``systemd_run_path`` there, so the envelope rendered
        # ``(platform=/usr/bin/systemd-run)`` and broke the contract
        # ``capability=<classification> (platform=<platform>)``.
        described = self._capability.describe(platform.system())
        classification, _, platform_part = described.partition(" (platform=")
        return Capability(
            available=False,
            reason=classification or reason or "transient units unavailable",
            detail=platform_part.rstrip(")").strip() or platform.system(),
            bus=probe_bus,
        )

    def _warn_on_probe_bus_staleness(self, spawn_bus: str) -> None:
        """Warn ONCE when the boot probe's bus differs from a spawn's bus.

        Review cycle-2 fold-in (accepted, non-blocking): a daemon that boots
        BEFORE ``/run/user/<uid>/bus`` exists probes the LEGACY bus, then
        spawns on the user bus (or the operator flips
        ``ENSEMBLE_TRANSIENT_BUS``).  The capability LINE then describes a
        manager this execution never touches.  The record existed only in the
        probe object; now ``Capability.bus`` carries it and the disagreement is
        loud ONCE per enforcer instead of invisible.
        """
        cap = self._capability
        probe_bus = (cap.bus if cap is not None else "") or ""
        if not probe_bus or probe_bus == spawn_bus:
            return
        if self._bus_mismatch_warned:
            return
        self._bus_mismatch_warned = True
        logger.warning(
            "ram-guard: the capability probe answered on bus=%s but this "
            "spawn resolves bus=%s — the probe ran before that manager was "
            "reachable (or the preference changed); each execution is "
            "single-bus (the bus rides the handle), but the capability line "
            "describes the PROBE's manager, not this spawn's",
            probe_bus,
            spawn_bus,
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
        # W2 — resolve the spawn bus ONCE per spawn (a boot before the user
        # bus exists must not pin the whole daemon generation to the legacy
        # bus).  The resolved bus rides on the handle so every later read /
        # kill for THIS execution uses the same manager.
        spawn_bus = self._bus_value()
        # The probe's bus is RECORDED (Capability.bus) — surface a probe/spawn
        # disagreement once (review cycle-2 fold-in).
        self._warn_on_probe_bus_staleness(spawn_bus)
        argv = build_service_argv(
            tracking_id=request.tracking_id,
            argv=list(request.argv),
            memory_max_bytes=int(budget_bytes),
            swap_max_bytes=self._swap_max_bytes,
            # The CURRENT directory, not ``/`` — systemd's default
            # WorkingDirectory is ``/``, and the tool's contract says
            # "current directory" (fix cluster C2).
            working_directory=request.cwd or os.getcwd(),
            env=dict(request.env),
            extra_env=None,
            tracking_env_var=OWNERSHIP_ENV_VAR_BY_LANE.get(request.lane),
            systemd_run_path=getattr(self._capability, "systemd_run_path", None)
            or "systemd-run",
            uid=self._resolved_uid(),
            gid=self._resolved_gid(),
            deny_unit_spawn=self._deny_unit_spawn,
            bus=spawn_bus,
        )
        kwargs: dict = {}
        if sys.platform != "win32":
            kwargs["start_new_session"] = True
        # The CLIENT's environment: on the user bus the two discovery vars
        # must be explicit (the daemon inherits no login session); the
        # legacy system bus keeps the historical inherit (env=None).
        spawn_env = _st.client_env(spawn_bus, self._resolved_uid())
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=request.stdin if request.stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=request.stdout if request.stdout is not None else asyncio.subprocess.PIPE,
            stderr=request.stderr if request.stderr is not None else asyncio.subprocess.STDOUT,
            cwd=request.cwd,
            env=spawn_env,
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
                # W2: the bus THIS execution was minted on — every later
                # read/kill for this handle uses it (single-bus execution).
                "bus": spawn_bus,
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

    def _resolved_uid(self) -> Optional[int]:
        """The payload's uid — the capability's, or the process's own.

        ``-1`` (the "unset" marker) resolves to ``os.geteuid()``.  It is
        NEVER 0: the system bus runs a payload as ROOT unless the uid is
        pinned (fix cluster C2).
        """
        raw = getattr(self._capability, "uid", None)
        if raw is None or int(raw) < 0:
            return os.geteuid()
        return int(raw)

    def _resolved_gid(self) -> Optional[int]:
        """The payload's gid — the capability's, or the process's own."""
        raw = getattr(self._capability, "gid", None)
        if raw is None or int(raw) < 0:
            return os.getegid()
        return int(raw)

    def _cgroup_path(self, unit: str, bus: str) -> Optional[Path]:
        """The unit's cgroup dir on ``bus`` (the ONE writer)."""
        return _cgroup_dir_for(
            unit,
            self._cgroup_root,
            cache=self._cgroup_cache,
            bus=bus,
        )

    def usage(self, handle: ArmedExecution) -> UsageBytes:
        """The cgroup's own accounting — no sampling needed."""
        if not handle.unit:
            return UsageBytes()
        cgroup = self._cgroup_path(handle.unit, self._handle_bus(handle))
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

    def unit_alive(self, handle: ArmedExecution) -> Optional[bool]:
        """Is the unit's cgroup still there?

        **Fix cycle C1 (M2).**  The unit's cgroup directory is the unit's
        LIVENESS: while it exists the payload may still be running, so the
        reservation must NOT go back to the fleet budget.  ``None`` ⇒ no
        unit (the question does not apply).
        """
        if not handle.unit:
            return None
        return self._cgroup_path(handle.unit, self._handle_bus(handle)) is not None

    def unit_cgroup_empty(self, handle: ArmedExecution) -> Optional[bool]:
        """Is the unit's cgroup EMPTY (no process lives in it)?

        **C1's liveness COMPLEMENT.**  The unit's cgroup DIRECTORY
        outliving its payload is not liveness: the directory is removed
        lazily by systemd, so a finished execution's unit can keep its
        directory for a long time.  An EMPTY ``cgroup.procs`` is the
        positive proof that the unit holds nothing — the unit's
        ``MemoryMax`` is held by nobody.

        ``True`` ⇒ ``cgroup.procs`` exists and is EMPTY.  ``False`` ⇒ at
        least one process is in the cgroup.  ``None`` ⇒ UNKNOWN (no
        unit, no resolvable cgroup path, unreadable file) — NEVER
        "empty".
        """
        if not handle.unit:
            return None
        directory = self._cgroup_path(handle.unit, self._handle_bus(handle))
        if directory is None:
            return None
        return _cgroup_procs_empty(directory)

    def unit_state(self, handle: ArmedExecution) -> Optional[UnitState]:
        """The unit's OWN state — the SAME cached read (NO extra fork).

        **THE PATH READER OWNS THE READ.**  ``_cgroup_dir_for`` is the
        cache's ONLY writer ⇒ the entry it writes ALWAYS carries the
        state AND the derived path ⇒ a state read can never leave a
        PARTIAL entry behind (the defect: a state-only entry made a
        later path read answer "the cgroup path is UNKNOWN" ⇒ "not
        alive", spuriously, inside the TTL).

        ``None`` ⇒ the state is UNKNOWN (no unit, or the read FAILED) —
        never "the unit vanished".
        """
        if not handle.unit:
            return None
        # ONE fork, ONE writer: the path reader performs the read and
        # caches the state AND the path ⇒ the entry is never partial.
        self._cgroup_path(handle.unit, self._handle_bus(handle))
        key = (str(handle.unit), str(self._cgroup_root))
        cached = self._cgroup_cache.get(key)
        if cached is _CACHE_ABSENT or not isinstance(cached, _CachedRead):
            return None
        state = cached.state
        if state is None:
            # the read FAILED ⇒ the state is UNKNOWN (never "gone").  A failed
            # read is cached as ``_CachedRead(state=None, ...)`` by
            # ``_cgroup_dir_for``, so the ``None`` check is the SINGLE test —
            # ``state.read_failed`` can never be True on a cached entry.
            return None
        return state

    def cgroup_cache_stats(self) -> Dict[str, int]:
        """The ``ControlGroup`` cache's counters (reads / hits / misses)."""
        return self._cgroup_cache.stats()

    # ── The kill ───────────────────────────────────────────────────────────

    def terminate(
        self, handle: ArmedExecution, *, force: bool = False
    ) -> bool:
        """Kill the UNIT — the whole cgroup, not the ``--wait`` client."""
        if not handle.unit:
            return False
        return kill_unit(
            handle.unit,
            signal="KILL" if force else "TERM",
            bus=self._handle_bus(handle),
        )

    # ── The verdict ────────────────────────────────────────────────────────

    def classify(
        self, handle: ArmedExecution, exit_code: Optional[int]
    ) -> ExitClass:
        """How did the execution end?  The unit's OWN state is the proof."""
        if not handle.unit:
            return ExitClass(
                kind=EXIT_UNATTRIBUTED, reason="no unit to classify"
            )
        outcome = read_unit_outcome(
            handle.unit,
            cgroup_root=self._cgroup_root,
            bus=self._handle_bus(handle),
        )
        if outcome.vanished:
            # The state READ faulted (rc≠0) — the cause is UNPROVABLE
            # (never mapped to success).  A merely not-found unit is NOT
            # vanished: its terminal fields are discarded upstream and
            # the client's exit code decides.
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

    def release(self, handle: ArmedExecution) -> bool:
        """Clean the unit up so no unit rows leak.

        **Returns the STOP CONFIRMATION (C1):** ``True`` iff the unit
        was stopped (its cgroup is empty ⇒ its payload is dead).  The
        confirmation was DISCARDED before — the caller (the lane) had no
        way to learn that the contained execution was really gone, and
        the guard's release therefore stayed REFUSED until the 25-tick
        sweep.
        """
        if not handle.unit:
            return False
        try:
            return bool(cleanup_unit(handle.unit, bus=self._handle_bus(handle)))
        except Exception:  # noqa: BLE001 — the cleanup never raises
            logger.warning(
                "ram-guard: unit cleanup failed (unit=%s)", handle.unit
            )
            return False


def _read_int_file(path: Path) -> Optional[int]:
    try:
        raw = path.read_text().strip()
    except (OSError, ValueError):
        return None
    if not raw.isdigit():
        return None
    return int(raw)


def _cgroup_procs_empty(directory: Path) -> Optional[bool]:
    """Is the cgroup's ``cgroup.procs`` EMPTY?  ``None`` ⇒ UNKNOWN.

    The file carries one pid per line ⇒ an empty (or whitespace-only)
    file means NO PROCESS lives in the cgroup.  A MISSING file is
    UNKNOWN, never "empty" (a threaded cgroup has no ``cgroup.procs``,
    and a failed read must never read as "the unit is empty").
    """
    try:
        raw = (directory / "cgroup.procs").read_text()
    except (OSError, ValueError):
        return None
    return not raw.split()


__all__ = [
    "CAPABILITY_AUTHORIZATION_DENIED",
    "CAPABILITY_DBUS_UNAVAILABLE",
    "CAPABILITY_OK",
    "CAPABILITY_SPAWN_FAILED",
    "CAPABILITY_SYSTEMD_RUN_ABSENT",
    "CAPABILITY_SYSTEMD_RUN_NOT_EXECUTABLE",
    "CONTAINMENT_KIND_SERVICE",
    "CONTAINMENT_KIND_TRACKED",
    "FORWARDED_ENV_NAMES",
    "TRACKING_ENV_BASH",
    "TRACKING_ENV_PROC",
    "TRIPWIRE_TOKEN",
    "BUS_SYSTEM",
    "BUS_USER",
    "bus_from_cgroup_path",
    "UNIT_PREFIX",
    "UNIT_SUFFIX",
    "CommandResult",
    "ContainmentCapability",
    "UnenforcedDenyFence",
    "UnitOutcome",
    "boot_sweep",
    "build_service_argv",
    "build_unit_name",
    "classify_spawn_failure",
    "cleanup_unit",
    "forward_env",
    "kill_unit",
    "LinuxCgroupEnforcer",
    "list_exec_units",
    "probe_capability",
    "read_unit_outcome",
    "run",
    "stop_unit",
]
