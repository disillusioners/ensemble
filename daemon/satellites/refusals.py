"""Refuse-BEFORE-probe predicates for the kingdom-node satellite ensure (D5, E12).

The ensure path must refuse outright — no probe, no signal, no unit — when
MY declared port cannot possibly be the satellite's: unset, malformed,
privileged, deny-listed, or equal to one of the kingdom-node's OWN
listeners or to a port another deployment on this host is known to use.

This module is PURE (no I/O, no /proc, no HTTP): it answers "may the
ensure even probe this port?" from the manifest row + the daemon's own
port facts. The caller audits ``refused-predicate:<code>`` and ENDS.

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

from dataclasses import dataclass
from typing import Any, Mapping, Optional

from daemon.services.metrics_listener import derive_metrics_port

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
    "MAX_PORT",
    "MIN_PORT",
    "PORT_FLOOR",
    "Refusal",
    "check_preprobe_refusals",
]
