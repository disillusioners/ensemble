"""Satellites subsystem — the satellite-node domain/model slice (Phase 1).

agents-ensemble SATELLITES build commission, USER-BUS pivot.

This package holds the release-internal, dependency-light building blocks of
the satellite-node ensure path. The ORCHESTRATION that wires them together
(start-time ensure: gate → refusals → probe → port kill → unit start) lives
in :mod:`daemon.satellites.ensure` — it is the only module here that touches
the manager, the DB and the real bus:

* :mod:`daemon.satellites.ensure` — the ensure-path ORCHESTRATION (arming
  gate → pre-probe refusals → liveness probe → terminate-by-port →
  transient-unit start, with the audit rows).
* :mod:`daemon.satellites.manifest` — the release-versioned manifest
  (deployments map, armed selector, allow/unit-owned names) + strict parse.
* :mod:`daemon.satellites.env_assembly` — the house ``.env`` loader +
  ``assemble_child_env`` (unit-owned values from the manifest ROW only) + the
  W6 self-assertion.
* :mod:`daemon.satellites.satellite_exec` — the release-internal ExecStart
  (``satellite-exec``): build env, role-guard, ``chdir``, exec ONCE.
* :mod:`daemon.satellites.identity` — the five-leg ARMING GATE (C1 physical
  identity, role, install layout, manifest row, boot-smoke hardening).
* :mod:`daemon.satellites.version` — E13 version resolution (local ``/proc``,
  never HTTP).
* :mod:`daemon.satellites.probe` — the six-shape HTTP liveness probe
  (``is_living_body`` / ``probe_liveness`` — the ensure lane's DEFAULT probe)
  + the MAIN-listener probes (``main_listener_live`` / the ASYNC twin the
  re-ensure tick uses) and the importable lane gate ``satellites_main_up``
  ("is the MAIN SERVING?", never the flapping readiness composite).
* :mod:`daemon.satellites.refusals` — the PURE refuse-BEFORE-probe predicates
  (port unset/invalid/deny-list/own-listener/other-deployment/ephemeral-main).
* :mod:`daemon.satellites.port_ops` — port occupancy (tri-state inode lookup,
  occupant attribution, the SIGTERM→SIGKILL ladder, safe by construction).
* :mod:`daemon.satellites.platform` — the D9 platform seam
  (``arm_supported``): only Linux arms (the USER-bus transient unit); macOS
  skips fail-closed (documented-only), Windows is unsupported.
* :mod:`daemon.satellites.start_unit` — the USER-BUS transient-unit start
  (``systemd-run --user`` argv plan, state query, failure classification).

Imports stay LAZY: importing :mod:`daemon.satellites` imports nothing heavy
(each module is imported by its consumer).
"""

__all__ = [
    "ensure",
    "manifest",
    "env_assembly",
    "satellite_exec",
    "identity",
    "version",
    "probe",
    "refusals",
    "port_ops",
    "platform",
    "start_unit",
]
