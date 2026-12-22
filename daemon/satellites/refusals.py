"""Refuse-BEFORE-probe predicates for the kingdom-node satellite ensure (D5, E12).

The ensure path must refuse outright — no probe, no signal, no unit — when
MY declared port cannot possibly be the satellite's: unset, malformed,
privileged, deny-listed, or equal to one of the kingdom-node's OWN
listeners or to a port another deployment on this host is known to use.

This module is PURE (no /proc, no HTTP, no processes): it answers "may the
ensure even probe this port?" from the manifest row + the daemon's own
port facts. The caller audits ``refused-predicate:<code>`` and ENDS.

The ONE file-presence read in this module — :func:`check_legacy_views_unit`
— goes through an injectable ``exists_fn`` (default ``os.path.exists``), so
the check stays deterministic and unit-testable without the real filesystem.

PRE-CUTOVER SIBLING (not a port leg — evaluated by the caller BEFORE this
port predicate; see :func:`check_legacy_views_unit`):
``refused-predicate:legacy-views-unit-present`` — the LIVE kingdom-node must
not arm while the LEGACY static ``ensemble-views.service`` unit is present
(on disk or wired to ``WantedBy=``/``PartOf=ensemble-main.service``): the
next main start would restart it via Wants and race the transient satellite
on the shared port.

Evaluation order (pinned — the codes below are evaluated in this order so
the reported code is deterministic):

1. ``refused-predicate:port-unset``      — ``bind_port`` absent/None
2. ``refused-predicate:port-invalid``    — non-int (strict parse) or outside 1..65535
3. ``refused-predicate:port-below-floor``— ``< 1024``
4. ``refused-predicate:port-deny-list``  — in :data:`DENY_LIST_PORTS`
5. ``refused-predicate:own-main-listener``   — == the kingdom-node's own listener port
6. ``refused-predicate:own-metrics-listener``— == the RESOLVED metrics listener port
7. ``refused-predicate:other-deployment-port`` — == any OTHER deployment row's port
8. ``refused-predicate:main-port-ephemeral`` — the kingdom-node's OWN main port is
   unset / 0 / ephemeral (boot-smoke hardening: a source-mode or rig boot with
   an unstable main port must never arm the kill path)

The CALLER's fallback tail — ``refused-predicate:unknown``
(:data:`UNCLASSIFIED_PREDICATE`) — is emitted when the refusal module answers
``refused=True`` but carries NO code. It is part of the CLOSED vocabulary
(:data:`PREDICATE_TAILS`) and is classified TRANSIENT by the monitor (a "no
code returned" condition is not a static fact — fail toward action).

The CALLER also emits two RUNTIME-READ refusals of its own on an occupancy
read failure — ``refused-predicate:occupant-tables-unreadable`` (the proc
tables could not be walked) and ``refused-predicate:occupant-unresolvable``
(a LISTEN inode with no resolvable holder). Both are members of
:data:`PREDICATE_TAILS` (so the vocabulary is closed over the WHOLE surface
the ensure path can emit) and are classified TRANSIENT by the monitor
(runtime-READ refusals; fail toward action). They are NOT legs of this module
— they are the CALLER's occupancy refusals — but they live in the same
closed list so the monitor's deterministic set
(:data:`~daemon.satellites.monitor.DETERMINISTIC_PREDICATE_TAILS`) is derived
from a truly closed vocabulary.

The metrics leg uses :func:`daemon.services.metrics_listener.derive_metrics_port`
(the RESOLVED inventory value — the explicit ``LIMITS_METRICS_LISTENER_PORT``
escape hatch wins over ``main+1``), NEVER local "main+1" arithmetic. When the
derived port is ``None`` (unusable main port / bad env value) that leg is
SKIPPED — the ephemeral-main leg below still fires for the unusable-main
shapes.

The "other deployment" leg is comparison-only data: in v1 only the LIVE row
is armed (C3), and the demo/dev rows exist PURELY as known-ports-of-others so
a manifest typo can never direct a kill at another deployment's satellite.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

from daemon.services.metrics_listener import derive_metrics_port

from .manifest import LIVE_DEPLOYMENT_NAME

#: The LEGACY static unit that must be gone BEFORE the pre-cutover arming
#: (it is ``WantedBy=``/``PartOf=ensemble-main.service`` + ``Restart=on-failure``
#: + ``RestartSec=10``: the next main start restarts it via Wants and races the
#: transient satellite on the shared port).
LEGACY_VIEWS_UNIT_NAME: str = "ensemble-views.service"


def _default_legacy_views_unit_paths() -> tuple[str, ...]:
    """The presence/enablement surfaces scanned for the legacy views unit.

    Standard system unit dirs, user unit dirs (``~/.config/systemd/user``
    expanded), and the two enablement ``.wants/`` marker dirs. File PRESENCE
    is the trigger (not ``active``): an enabled-but-dead unit still races the
    next main start via Wants — the check must be read-only and subprocess-free
    (it runs on the boot path and must be unit-testable).
    """
    paths = [
        f"/etc/systemd/system/{LEGACY_VIEWS_UNIT_NAME}",
        f"/run/systemd/system/{LEGACY_VIEWS_UNIT_NAME}",
        f"/usr/lib/systemd/system/{LEGACY_VIEWS_UNIT_NAME}",
        f"/lib/systemd/system/{LEGACY_VIEWS_UNIT_NAME}",
        f"/etc/systemd/user/{LEGACY_VIEWS_UNIT_NAME}",
        f"/run/systemd/user/{LEGACY_VIEWS_UNIT_NAME}",
        f"/etc/systemd/system/ensemble-main.service.wants/{LEGACY_VIEWS_UNIT_NAME}",
        f"/etc/systemd/system/multi-user.target.wants/{LEGACY_VIEWS_UNIT_NAME}",
    ]
    try:
        user_unit = Path.home() / ".config" / "systemd" / "user" / LEGACY_VIEWS_UNIT_NAME
        paths.insert(6, str(user_unit))
    except Exception:  # noqa: BLE001 — no resolvable home ⇒ the user-unit dir is simply unscanned
        pass
    return tuple(paths)


#: The default presence surfaces (module-level so the signature default is a
#: stable tuple; tests inject ``paths=`` and never depend on the real FS).
LEGACY_VIEWS_UNIT_PATHS: tuple[str, ...] = _default_legacy_views_unit_paths()

#: Ports the ensure may NEVER target, even on a typo. Documented membership:
#: 22 (ssh), 5432/5433 (PostgreSQL — live + the rancher listener), 3306
#: (MySQL/MariaDB), 6379 (Redis). A manifest typo must not be able to aim
#: the E8(d) kill at the dev sandbox's same-uid PG port.
DENY_LIST_PORTS: frozenset[int] = frozenset({
    22,    # ssh
    5432,  # PostgreSQL (primary)
    5433,  # PostgreSQL (rancher / local listener)
    3306,  # MySQL / MariaDB
    6379,  # Redis
})

#: Privileged-port floor (D5 W1c): below this a non-root bind is impossible
#: and the target is almost certainly a daemon typo.
PORT_FLOOR = 1024

#: TCP port range for the strict manifest parse.
MIN_PORT = 1
MAX_PORT = 65535

#: The ephemeral range (Linux ``ip_local_port_range`` default): a kingdom-node
#: whose OWN main port sits here is not a stable armed deployment (boot-smoke
#: hardening — source-mode / rig boots bind 0 or an ephemeral port).
EPHEMERAL_PORT_MIN = 32768
EPHEMERAL_PORT_MAX = 60999

#: The UNCLASSIFIED predicate tail — the shape the CALLER falls back to when
#: the refusal module answers ``refused=True`` but carries NO code (a
#: "no code returned" condition — NOT a static fact). It is DECLARED here (not
#: left to fall out of the vocabulary by accident) so the monitor's
#: classification is explicit: it is TRANSIENT (fail toward action, never
#: toward blindness) — see ``daemon.satellites.monitor.TRANSIENT_PREDICATE_TAILS``.
#: The outcome string stays ``refused-predicate:unknown`` (vocabulary
#: stability — a rename would break every historical row's shape).
UNCLASSIFIED_PREDICATE = "unknown"

#: The CLOSED list of every ``refused-predicate:<tail>`` this module can emit
#: (the pre-cutover sibling first, then the port legs in the module docstring's
#: pinned evaluation order; the TUPLE order is documentary — the SET is what
#: consumers use). This is the source of truth for retry classification:
#: ``daemon/satellites/monitor.py`` derives its DETERMINISTIC predicate set
#: from this list MINUS the transient tails, so a NEW predicate here is
#: deterministic by DEFAULT (a static fact is never retried forever) and a
#: runtime-READ refusal must be declared transient explicitly, never by
#: omission.
#:
#: The list is CLOSED over the WHOLE ``refused-predicate:*`` surface the ENSURE
#: path can emit — it includes the CALLER's fallback tail
#: (:data:`UNCLASSIFIED_PREDICATE`) AND the two RUNTIME-READ tails the CALLER
#: (``daemon/satellites/ensure.py``) emits itself when its occupancy read is
#: unreadable or its holder is unresolvable
#: (``occupant-tables-unreadable`` / ``occupant-unresolvable`` — a "no code
#: returned"-class runtime read, so the monitor classifies them TRANSIENT).
#: Without those two an undeclared tail could reappear silently; with them the
#: closure claim below is TRUE (the vocabulary pin asserts the membership, and
#: it derives the emitted set from the ensure module's own emit sites).
PREDICATE_TAILS: tuple[str, ...] = (
    "legacy-views-unit-present",
    "port-unset",
    "port-invalid",
    "port-below-floor",
    "port-deny-list",
    "own-main-listener",
    "own-metrics-listener",
    "other-deployment-port",
    "main-port-ephemeral",
    UNCLASSIFIED_PREDICATE,
    # The CALLER's two runtime-READ refusals (ensure.py's occupancy read).
    "occupant-tables-unreadable",
    "occupant-unresolvable",
)


@dataclass(frozen=True)
class Refusal:
    """The pre-probe verdict.

    ``refused=False`` ⇒ proceed to the probe. On refusal, ``code`` is the
    literal ``refused-predicate:<tail>`` string the caller writes to the
    audit row and ``detail`` explains the evidence in one line.
    """

    refused: bool
    code: Optional[str] = None
    detail: str = ""


def _refuse(tail: str, detail: str) -> Refusal:
    return Refusal(refused=True, code=f"refused-predicate:{tail}", detail=detail)


def check_legacy_views_unit(
    *,
    self_env: Optional[str],
    exists_fn: Callable[[str], bool] = os.path.exists,
    paths: Sequence[str] = LEGACY_VIEWS_UNIT_PATHS,
) -> Refusal:
    """Refuse the LIVE ensure while the LEGACY ``ensemble-views.service`` exists.

    The pre-cutover guard: on the LIVE kingdom-node, a present/enabled legacy
    views unit (``WantedBy=``/``PartOf=ensemble-main.service``) is restarted by
    the next main start via Wants and races the transient satellite on the
    shared port. The check refuses BEFORE any probe, signal or start (audit +
    loud alarm by the caller).

    SCOPING (⚠️ deliberate): refuses ONLY when ``self_env`` is the LIVE
    deployment (:data:`daemon.satellites.manifest.LIVE_DEPLOYMENT_NAME`) AND
    at least one path exists. Any other self-env (e.g. ``dev-fenced-rig``) is
    NOT refused — this host is also the live host, and the fenced rig must
    keep producing ``started:ok``.

    DETERMINISTIC + READ-ONLY: file PRESENCE via the injected ``exists_fn``
    (default ``os.path.exists``) over ``paths`` — no subprocess, no D-Bus, no
    ``systemctl`` (works on the boot path, never mutates unit state, and is
    unit-testable with ``tmp_path`` surfaces).

    Returns:
        :class:`Refusal` — ``refused=True`` with the literal code
        ``refused-predicate:legacy-views-unit-present`` when live + present;
        otherwise ``refused=False``.
    """
    if self_env != LIVE_DEPLOYMENT_NAME:
        return Refusal(
            refused=False,
            code=None,
            detail=(
                f"self_env={self_env!r} is not {LIVE_DEPLOYMENT_NAME!r} — "
                "legacy views-unit check skipped"
            ),
        )
    present: list[str] = []
    for path in paths:
        try:
            if exists_fn(path):
                present.append(str(path))
        except OSError:  # pragma: no cover - defensive; exists() rarely raises
            continue
    if not present:
        return Refusal(
            refused=False,
            code=None,
            detail=f"legacy {LEGACY_VIEWS_UNIT_NAME} absent from all known unit surfaces",
        )
    return _refuse(
        "legacy-views-unit-present",
        f"legacy {LEGACY_VIEWS_UNIT_NAME} present at: " + ", ".join(present),
    )


def _as_int(value: Any) -> Optional[int]:
    """Strict int coercion for a *declared* value: bools and strings are NOT ints.

    The manifest is strict-parse by design (D3: "non-int port ⇒ refuse
    ensure"); a quoted ``"9850"`` is a manifest defect, not a port.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def _main_port_unstable(own_main_port: Any, main_port_raw: Any) -> Optional[str]:
    """Return a detail string when the kingdom-node's own main port is unstable.

    ``None`` ⇒ stable (the ensure may arm). Both the RAW config value and
    the RESOLVED int are checked: an unresolved template / garbage raw value
    is as disqualifying as an explicit 0 or an ephemeral bind.
    """
    if main_port_raw is not None:
        if isinstance(main_port_raw, bool):
            return f"main_port_raw={main_port_raw!r} is not a port"
        if isinstance(main_port_raw, int):
            raw_int: Optional[int] = main_port_raw
        else:
            try:
                raw_int = int(str(main_port_raw).strip())
            except (TypeError, ValueError):
                return f"main_port_raw={main_port_raw!r} is unresolved/non-numeric"
        if raw_int == 0:
            return "main_port_raw=0 (no stable main port)"
        if EPHEMERAL_PORT_MIN <= raw_int <= EPHEMERAL_PORT_MAX:
            return f"main_port_raw={raw_int} in the ephemeral band"
    if own_main_port is None:
        return "own_main_port is unset"
    if isinstance(own_main_port, bool):
        return f"own_main_port={own_main_port!r} is not a port"
    try:
        own_int = int(own_main_port)
    except (TypeError, ValueError):
        return f"own_main_port={own_main_port!r} is not a port"
    if own_int == 0:
        return "own_main_port=0 (no stable main port)"
    if EPHEMERAL_PORT_MIN <= own_int <= EPHEMERAL_PORT_MAX:
        return f"own_main_port={own_int} in the ephemeral band"
    return None


def _row_port(row: Any) -> Optional[int]:
    """Extract a deployment row's ``bind_port`` (attr or mapping form)."""
    if row is None:
        return None
    if isinstance(row, Mapping):
        value = row.get("bind_port")
    else:
        value = getattr(row, "bind_port", None)
    return _as_int(value)


def _row_name(row: Any) -> Optional[str]:
    if row is None:
        return None
    if isinstance(row, Mapping):
        return row.get("name")
    return getattr(row, "name", None)


def _deployment_rows(manifest: Any) -> Mapping[str, Any]:
    """The manifest's ``deployments`` map (dict name → row); {} when absent.

    ``manifest`` is accepted duck-typed so this module stays decoupled from
    the manifest package (core-owned, evolving concurrently): any object
    with a ``deployments`` mapping, or a plain mapping itself, works.
    """
    if manifest is None:
        return {}
    if isinstance(manifest, Mapping):
        deployments = manifest.get("deployments")
    else:
        deployments = getattr(manifest, "deployments", None)
    if isinstance(deployments, Mapping):
        return deployments
    return {}


def check_preprobe_refusals(
    *,
    deployment: Any,
    manifest: Any,
    own_main_port: Optional[int],
    metrics_env_value: Optional[str] = None,
    main_port_raw: Any = None,
) -> Refusal:
    """Refuse BEFORE the probe (D5/E12; see the module docstring for order).

    Args:
        deployment: MY manifest row (duck-typed: ``bind_port`` attr or key).
        manifest: the satellite manifest carrying ``deployments:``
            (duck-typed mapping/attr). May be ``None`` — the
            other-deployment leg is then skipped (detail says so).
        own_main_port: the kingdom-node's OWN resolved listener port
            (``config.daemon.port``).
        metrics_env_value: the raw ``LIMITS_METRICS_LISTENER_PORT`` value,
            if set — fed to ``derive_metrics_port`` (never "main+1" here).
        main_port_raw: the RAW main-port config value (pre-resolution) for
            the boot-smoke hardening leg.

    Returns:
        :class:`Refusal` — ``refused=False`` means "probe may proceed".

    SIBLING (evaluated by the caller BEFORE this port predicate):
        :func:`check_legacy_views_unit` — the pre-cutover
        ``refused-predicate:legacy-views-unit-present`` guard. Same
        :class:`Refusal` shape; no signature change here (the legacy check is
        a separate call so its live-only scoping stays explicit).
    """
    port = _row_port(deployment)
    if port is None:
        # Distinguish "absent/None" (port-unset) from "present but not an int"
        # (port-invalid) — the raw value decides.
        raw = None
        if isinstance(deployment, Mapping):
            raw = deployment.get("bind_port")
        elif deployment is not None:
            raw = getattr(deployment, "bind_port", None)
        if raw is None:
            return _refuse("port-unset", "deployment row carries no bind_port")
        return _refuse("port-invalid", f"bind_port={raw!r} is not an integer (strict parse)")

    if not (MIN_PORT <= port <= MAX_PORT):
        return _refuse("port-invalid", f"bind_port={port} outside {MIN_PORT}..{MAX_PORT}")
    if port < PORT_FLOOR:
        return _refuse("port-below-floor", f"bind_port={port} below the privileged floor {PORT_FLOOR}")
    if port in DENY_LIST_PORTS:
        return _refuse("port-deny-list", f"bind_port={port} is in the deny-list {sorted(DENY_LIST_PORTS)}")

    if own_main_port is not None and port == own_main_port:
        return _refuse(
            "own-main-listener",
            f"bind_port={port} == the kingdom-node's own listener (config.daemon.port)",
        )

    derived_metrics = derive_metrics_port(own_main_port, metrics_env_value)
    if derived_metrics is not None and port == derived_metrics:
        return _refuse(
            "own-metrics-listener",
            f"bind_port={port} == the RESOLVED metrics listener port "
            f"(derive_metrics_port({own_main_port!r}, {metrics_env_value!r}) -> {derived_metrics})",
        )

    my_name = _row_name(deployment)
    for name, row in _deployment_rows(manifest).items():
        if row is deployment or (my_name is not None and _row_name(row) == my_name):
            continue  # MY OWN row is not "another deployment"
        other_port = _row_port(row)
        if other_port is not None and other_port == port:
            return _refuse(
                "other-deployment-port",
                f"bind_port={port} == deployment {name!r}'s port {other_port}",
            )

    unstable = _main_port_unstable(own_main_port, main_port_raw)
    if unstable is not None:
        return _refuse("main-port-ephemeral", f"kingdom-node main port unstable: {unstable}")

    return Refusal(refused=False, code=None, detail=f"bind_port={port} may be probed")


__all__ = [
    "DENY_LIST_PORTS",
    "EPHEMERAL_PORT_MAX",
    "EPHEMERAL_PORT_MIN",
    "LEGACY_VIEWS_UNIT_NAME",
    "LEGACY_VIEWS_UNIT_PATHS",
    "MAX_PORT",
    "MIN_PORT",
    "PORT_FLOOR",
    "PREDICATE_TAILS",
    "Refusal",
    "UNCLASSIFIED_PREDICATE",
    "check_legacy_views_unit",
    "check_preprobe_refusals",
]
