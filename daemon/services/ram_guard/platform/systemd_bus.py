"""``ram_guard.platform.systemd_bus`` — the ONE bus + cgroup-leaf helper.

**Import-freeze placement (2026-12-19).**  This is a STDLIB-ONLY leaf
module inside the ``ram_guard`` platform seam.  The bus/leaf decisions are
shared by three callers: the RAM-guard exec lane (this package), the
upgrade lanes (``daemon/tools/upgrade_journal.py``) and the disk watchdog
(``daemon/services/disk_watchdog/owner_tap.py``).  The ``ram_guard``
package imports NOTHING from ``daemon/`` (arch §7 / §15 B7), so the shared
helper lives HERE and the permitted direction ``tools/* → ram_guard``
carries it outward.  ``daemon/systemd_transient.py`` is a thin re-export
shim over this module, kept so the existing test/import names resolve.

**Why this module exists.**  The daemon's transient systemd units (the
RAM-guard exec lane's ``ensemble-exec-*`` services and the upgrade lanes'
``ensemble-upgrade-*`` / ``ensemble-restart-*`` services) were minted on the
**SYSTEM bus**, which needs a polkit grant.  That grant
(``/etc/polkit-1/rules.d/46-ensemble-transient-scope.rules``) carries a
``unit == null → YES`` branch; on systemd 255 polkit passes NULL details for
EVERY ``manage-units`` check, so the rule authorises ``nea`` for ALL unit
ops and cannot be narrowed (v257+ passes ``unit``).  It is being REVOKED.

The USER manager already runs as the daemon's own user (``user@<uid>.service``,
``Linger=yes``) and consults NO polkit for unit minting — bus ownership is the
authorisation.  This module is the single place that decides WHICH bus a
transient unit goes to, how the user-bus client is reached (the two
bus-discovery env vars), and how a unit's cgroup leaf is recognised on EITHER
bus.

**The two leaf shapes** (measured on this host, 2026-12-19)::

    user manager:  user.slice/user-<uid>.slice/user@<uid>.service/app.slice/<unit>
    system manager: /system.slice/<unit>

**Transition safety.**  Units minted by a PRE-migration daemon live on the
system manager and must still be swept after the promote restart.  The
matcher therefore accepts BOTH shapes — that is a deliberate choice, stated
here: the legacy system leaf is accepted by
:func:`leaf_matches_unit` forever, but nothing MINTS on the system bus
unless the operator explicitly opts in (:func:`resolve_spawn_bus`).

**Bus selection.**  ``ENSEMBLE_TRANSIENT_BUS`` = ``auto`` (default) /
``user`` / ``system``:

* ``auto``     — user manager when reachable, else the LEGACY system bus with
                 a loud warning (a root-daemon host has no ``/run/user/0``;
                 refusing outright there would break promotes entirely);
* ``user``     — user manager ONLY; no silent system-bus fallback (a missing
                 user manager fails the spawn loudly);
* ``system``   — an EXPLICIT opt-in to the legacy path; every use logs the
                 revocation consequence.

**Executor effective uid per bus (B3 contract, 2026-12-19).**

* USER bus — a transient unit runs as the DAEMON's own uid (no
  ``--uid``/``--gid``; the user manager refuses identity switching with
  ``216/GROUP``).  The promote/restart payload therefore runs as uid 1000;
  controlling a SYSTEM unit (``ensemble-main.service``) or a system timer
  requires the allowlisted ``sudo -n`` authz path — ``sc_manage`` in
  ``scripts/upgrade/lib.sh`` and ``_python_system_manage_argv`` in
  ``daemon/tools/upgrade_journal.py`` — once the over-broad polkit grant is
  revoked.  This is the CONTRACT the code pins; it is not "silently"
  de-privileged.
* LEGACY system bus — UNCHANGED legacy semantics: a root-daemon pre-flip
  executor runs as root and mints/controls system units directly; the
  ``--uid``/``--gid`` pin for the post-Layer-1 service-user shape is
  byte-preserved (``upgrade_journal.build_service_argv``).

Nothing here raises, nothing here writes.  Pure decisions + argv assembly.
"""

from __future__ import annotations

import logging
import os
import stat
from typing import Dict, Iterable, MutableMapping, Optional

logger = logging.getLogger(__name__)

#: The two buses a transient unit can be minted on.
BUS_USER = "user"
BUS_SYSTEM = "system"
#: The default preference — user manager first, loud legacy fallback.
BUS_AUTO = "auto"

#: The operator knob (read at use time; never cached here).
TRANSIENT_BUS_ENV = "ENSEMBLE_TRANSIENT_BUS"

#: The legacy-path warning, shared by every reporter so the wording is ONE
#: string (tests pin it).
LEGACY_SYSTEM_BUS_WARNING = (
    "LEGACY system-bus transient path: the over-broad polkit grant "
    "(46-ensemble-transient-scope.rules) is being revoked and this path will "
    "FAIL CLOSED once it is — migrate to the user bus (ENSEMBLE_TRANSIENT_BUS=user)"
)


def configured_bus_preference(environ: Optional[MutableMapping[str, str]] = None) -> str:
    """The operator's bus preference: ``auto`` (default) | ``user`` | ``system``.

    Any other value (unset, empty, junk) is treated as ``auto`` — the knob
    never makes the daemon refuse to spawn because of a typo.
    """
    raw = (environ if environ is not None else os.environ).get(TRANSIENT_BUS_ENV, "")
    value = str(raw or "").strip().lower()
    if value in (BUS_USER, BUS_SYSTEM):
        return value
    return BUS_AUTO


def user_runtime_dir(uid: Optional[int] = None) -> str:
    """``/run/user/<uid>`` — the user manager's runtime dir."""
    return "/run/user/%d" % int(os.geteuid() if uid is None else uid)


def user_bus_path(uid: Optional[int] = None) -> str:
    """``/run/user/<uid>/bus`` — the user bus socket."""
    return user_runtime_dir(uid) + "/bus"


def user_manager_available(uid: Optional[int] = None, *, bus_path: Optional[str] = None) -> bool:
    """Is a user manager (hence a user bus) reachable for ``uid``?

    The evidence is the BUS SOCKET itself: ``/run/user/<uid>/bus`` exists and
    is a socket.  A user manager without a bus cannot mint a transient unit,
    and ``Linger=yes`` keeps the bus present with no login session — which is
    the live host's shape.  Never raises.
    """
    path = bus_path if bus_path is not None else user_bus_path(uid)
    try:
        st = os.stat(path)
    except OSError:
        return False
    return stat.S_ISSOCK(st.st_mode)


def user_bus_env(uid: Optional[int] = None) -> Dict[str, str]:
    """The two bus-discovery variables the user-bus CLIENT needs.

    Non-secret (socket addresses only).  ``systemd-run --user`` and
    ``systemctl --user`` refuse to locate the user bus without them when the
    caller does not inherit a login session's environment — which is exactly
    the daemon's shape under ``ensemble-main.service``.
    """
    return {
        "XDG_RUNTIME_DIR": user_runtime_dir(uid),
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=" + user_bus_path(uid),
    }


def ensure_user_bus_env(
    env: Optional[MutableMapping[str, str]], uid: Optional[int] = None
) -> Dict[str, str]:
    """A COPY of ``env`` guaranteed to carry both user-bus discovery vars.

    An already-set value is PRESERVED (an operator with a non-default socket
    path keeps it); only a missing name is filled.  Never mutates the input.
    """
    out: Dict[str, str] = dict(env or {})
    for name, value in user_bus_env(uid).items():
        if not out.get(name):
            out[name] = value
    return out


def client_env(
    bus: str, uid: Optional[int] = None, environ: Optional[MutableMapping[str, str]] = None
) -> Optional[Dict[str, str]]:
    """The env the systemd CLIENT is spawned with.

    ``None`` means "inherit the daemon's environment" — the historical
    shape, kept for the system bus (a root daemon already reaches the system
    bus without help).  The USER bus gets an explicit copy carrying the two
    discovery vars, because the daemon does not inherit a login session.
    """
    if bus != BUS_USER:
        return None
    base = environ if environ is not None else os.environ
    return ensure_user_bus_env(dict(base), uid)


def bus_flag(bus: str) -> list[str]:
    """``["--user"]`` for the user bus, ``[]`` for the system bus."""
    return ["--user"] if bus == BUS_USER else []


def systemctl_argv(
    bus: str, *args: str, systemctl: str = "systemctl"
) -> list[str]:
    """``systemctl [--user] <args…>`` for ``bus``."""
    return [systemctl] + bus_flag(bus) + [str(a) for a in args]


def systemd_run_argv(
    bus: str, *args: str, systemd_run: str = "systemd-run"
) -> list[str]:
    """``systemd-run [--user] <args…>`` for ``bus``."""
    return [systemd_run] + bus_flag(bus) + [str(a) for a in args]


def escape_execstart_argv(items: Iterable[str]) -> list[str]:
    """Escape the PAYLOAD argv items that systemd turns into ``ExecStart=``.

    **The rule: every ``$`` becomes ``$$``.**  ``systemd-run … -- <payload>``
    hands ``<payload>`` to the manager, which stores it as the transient
    unit's ``ExecStart=`` and applies ExecStart-style expansion to it BEFORE
    the payload's ``/bin/sh`` runs.  Measured on systemd 255 (2026-12-22):

    * ``$$`` renders ONE literal ``$``;
    * ``${NAME}`` is replaced from the UNIT's environment (EMPTY when the
      name is absent) — silently different from the shell's own value;
      ``${#NAME}`` is eaten the same way; ``${NAME:-default}`` passes
      through; a bare ``$NAME`` is never touched.

    Doubling every ``$`` makes systemd's expansion the exact inverse of the
    original text: the payload's shell receives the bytes the caller wrote
    (an agent's ``${VAR}`` stays ``${VAR}``, its ``$$`` stays ``$$`` = the
    shell's PID idiom).

    **``%`` is NOT escaped.**  A measured probe (same day) ran
    ``echo pct_n=[%n] pct_h=[%h]`` through the real unit lane: the unit's
    ``ExecStart`` held ``%n``/``%h`` verbatim and the shell printed them
    verbatim, so systemd does not expand specifiers at this seam.
    Escaping ``%`` would BREAK ``date +%H`` and ``printf '%s'``.

    **Bus scope of that probe (measured 2026-12-22, USER bus ONLY).**  The
    ``%`` measurement above was taken on the USER bus; the SYSTEM bus was
    NOT measured.  The residual is expected to be SMALL: a transient unit's
    ``ExecStart`` arrives over D-Bus — it is NOT parsed from a unit file —
    so the specifier behaviour is bus-INDEPENDENT BY CONSTRUCTION, i.e.
    EXPECTED to match on the system bus, not MEASURED there.

    ``;`` inside one item is safe: the payload is an argv ARRAY, so no shell
    parses it again (measured: ``echo sc=['a;b']`` reached the shell intact).

    Only argv items AFTER the ``--`` separator are ExecStart: ``--setenv=``,
    ``--property=``, ``--working-directory=`` and ``--unit=`` values are
    NOT expanded and must be passed through untouched.

    Applied EXACTLY ONCE, inside each unit-minting builder
    (:func:`linux_cgroup.build_service_argv` and
    :func:`upgrade_journal.build_service_argv`) — never by a caller.  The
    proof pack is ``ram_guard_execstart_brace_escape_unit_test``.
    """
    return [str(item).replace("$", "$$") for item in items]


def resolve_spawn_bus(
    preference: Optional[str] = None,
    *,
    uid: Optional[int] = None,
    environ: Optional[MutableMapping[str, str]] = None,
    bus_path: Optional[str] = None,
    warn: bool = True,
) -> tuple[str, str]:
    """``(bus, reason)`` — the bus a NEW transient unit goes to.

    ``reason`` is "" on a clean user-bus selection, else a short evidence
    tail the caller can journal/log.  The legacy system bus is NEVER chosen
    silently: an explicit opt-in logs the revocation consequence, and an
    ``auto`` fallback (user manager unreachable) logs it too.

    ``warn=False`` suppresses the legacy-path warning for callers that only
    want the DECISION (e.g. the upgrade detector, which probes the actual
    mint and leaves the ONE runtime warning to the spawn site).  The
    decision policy itself stays single-sourced here.
    """
    pref = preference or configured_bus_preference(environ)
    if pref == BUS_SYSTEM:
        if warn:
            logger.warning(LEGACY_SYSTEM_BUS_WARNING + " (explicit opt-in)")
        return BUS_SYSTEM, "explicit opt-in (legacy system bus)"
    if pref == BUS_USER:
        if user_manager_available(uid, bus_path=bus_path):
            return BUS_USER, ""
        return BUS_USER, "user manager unavailable (no bus at %s)" % (
            bus_path if bus_path is not None else user_bus_path(uid)
        )
    # auto
    if user_manager_available(uid, bus_path=bus_path):
        return BUS_USER, ""
    if warn:
        logger.warning(
            LEGACY_SYSTEM_BUS_WARNING + " (auto fallback: user manager unreachable)"
        )
    return BUS_SYSTEM, "auto fallback: user manager unreachable (legacy system bus)"


def unit_leaf_user(unit: str, uid: Optional[int] = None) -> str:
    """The user manager's app.slice leaf for ``unit`` (absolute, no leading slash duplication)."""
    u = int(os.geteuid() if uid is None else uid)
    return "user.slice/user-%d.slice/user@%d.service/app.slice/%s" % (u, u, unit)


def unit_leaf_system(unit: str) -> str:
    """The legacy system manager's leaf for ``unit``."""
    return "/system.slice/%s" % unit


def unit_leaf(unit: str, bus: str, uid: Optional[int] = None) -> str:
    """The leaf for ``unit`` on ``bus``."""
    return unit_leaf_user(unit, uid) if bus == BUS_USER else unit_leaf_system(unit)


def unit_name_from_leaf(cgroup_path: str) -> str:
    """The unit basename inside a cgroup path ("" when the leaf is not a unit).

    A cgroup path's last segment IS the unit's escaped name on both managers
    (``app.slice/<unit>.service`` / ``system.slice/<unit>.service``).  Only
    ``.service`` / ``.scope`` leaves are unit names — a ``.slice`` or a bare
    directory name is not.
    """
    if not cgroup_path:
        return ""
    leaf = str(cgroup_path).rstrip("/").rsplit("/", 1)[-1]
    if leaf.endswith(".service") or leaf.endswith(".scope"):
        return leaf
    return ""


def unit_in_cgroup_path(
    cgroup_path: str, prefixes: Optional[tuple] = None
) -> str:
    """The first unit-name segment inside a cgroup path ("" when none).

    A process's ``/proc/<pid>/cgroup`` path names its unit as ONE path
    segment (``…/app.slice/<unit>.service`` on the user manager,
    ``/system.slice/<unit>.service`` on the system manager).  A nested
    cgroup a payload created inside the unit is still UNDER that segment, so
    scanning segments (not just the leaf) keeps the attribution working
    after a unit creates child cgroups.  ``prefixes`` optionally restricts
    the match to given unit-name prefixes.
    """
    if not cgroup_path:
        return ""
    segments = [seg for seg in str(cgroup_path).split("/") if seg]
    # DEEPEST first: a user-manager path carries ``user@<uid>.service``
    # ABOVE the transient unit, and a nested child cgroup sits BELOW it —
    # the innermost matching segment is the unit the process belongs to.
    for segment in reversed(segments):
        # The unit-name test lives ONCE in unit_name_from_leaf.
        if not unit_name_from_leaf(segment):
            continue
        if prefixes and not any(segment.startswith(p) for p in prefixes):
            continue
        return segment
    return ""


def _norm(path: str) -> str:
    return "/" + str(path or "").strip("/")


def bus_from_cgroup_path(
    cgroup_path: str, *, uid: Optional[int] = None
) -> Optional[str]:
    """The manager a cgroup path belongs to: ``BUS_USER`` / ``BUS_SYSTEM`` / ``None``.

    The path shapes are the two leaves this module already owns
    (:func:`unit_leaf_user` / :func:`unit_leaf_system`): a unit's own
    ``ControlGroup`` is exactly one leaf, and a nested child cgroup sits
    UNDER it.  The unit name comes from :func:`unit_name_from_leaf`; the
    match is the normalized leaf, or the leaf as a directory prefix (a
    nested child).  No new parser, no new shape knowledge.

    ``None`` ⇒ the path is not a recognised unit leaf (empty, a slice, an
    escaped name, …) and the caller must fall back to its own bus.
    """
    # The DEEPEST unit-name segment: a nested child cgroup sits BELOW the
    # unit, so the leaf alone is not the unit there.
    unit = unit_in_cgroup_path(cgroup_path)
    if not unit:
        return None
    target = _norm(cgroup_path)
    for bus, leaf in (
        (BUS_USER, unit_leaf_user(unit, uid)),
        (BUS_SYSTEM, unit_leaf_system(unit)),
    ):
        candidate = _norm(leaf)
        if target == candidate or target.startswith(candidate + "/"):
            return bus
    return None


def leaf_matches_unit(
    cgroup_path: str,
    unit: str,
    *,
    bus: Optional[str] = None,
    uid: Optional[int] = None,
) -> bool:
    """Does ``cgroup_path`` denote ``unit``'s cgroup leaf?

    **Transition safety (deliberate):** with ``bus=None`` BOTH leaf shapes
    match — the user manager's ``…/app.slice/<unit>`` and the legacy
    ``/system.slice/<unit>`` — so a stale system-bus unit from the
    pre-migration daemon is still recognised.  This is a LEAF MATCHER
    helper (exercised by the tests; available to callers that must resolve
    a cgroup path to a unit); the boot sweep's transition safety rides on
    its own per-bus enumeration (``list_exec_units`` walks BOTH managers),
    not on this matcher.  Pass an explicit ``bus`` to pin the check to one
    manager.

    A path whose leaf merely EQUALS the unit name but lives under no known
    manager slice still matches via the basename arm — cgroup hierarchies
    differ across distros and the basename is the unit on both managers.
    """
    if not cgroup_path or not unit:
        return False
    target = _norm(cgroup_path)
    candidates = []
    if bus in (None, BUS_USER):
        candidates.append(unit_leaf_user(unit, uid))
    if bus in (None, BUS_SYSTEM):
        candidates.append(unit_leaf_system(unit))
    for candidate in candidates:
        if target == _norm(candidate):
            return True
    if bus is not None:
        # An explicit bus is STRICT: only that manager's exact leaf.
        return False
    # Transition-tolerant (bus=None): the unit naming ANY path segment
    # matches — covers a nested child cgroup created inside the unit.
    return unit in [seg for seg in target.split("/") if seg]


__all__ = [
    "BUS_AUTO",
    "BUS_SYSTEM",
    "BUS_USER",
    "LEGACY_SYSTEM_BUS_WARNING",
    "TRANSIENT_BUS_ENV",
    "bus_flag",
    "bus_from_cgroup_path",
    "client_env",
    "configured_bus_preference",
    "ensure_user_bus_env",
    "escape_execstart_argv",
    "leaf_matches_unit",
    "resolve_spawn_bus",
    "systemctl_argv",
    "systemd_run_argv",
    "unit_in_cgroup_path",
    "unit_leaf",
    "unit_leaf_system",
    "unit_leaf_user",
    "unit_name_from_leaf",
    "user_bus_env",
    "user_bus_path",
    "user_manager_available",
    "user_runtime_dir",
]
