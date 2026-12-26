"""``daemon.services.disk_watchdog`` — the system-level disk watchdog.

DESIGN NOTE (the package contract — read this first)
====================================================

The watchdog is ONE in-process pipeline, armed at daemon lifespan
startup and never mediated by an agent, a shell, or an LLM:

    sampler → evaluator → fences → actuation → alerts → liveness

* **sampler** — an in-process thread (own thread, mirrors the
  ``MetricsSampler`` shape) that reads ``os.statvfs(mount)`` and
  appends to a bounded RAM ring AND persists each sample to Postgres
  IN-PROCESS through the daemon's own engine/pool. No subprocess, no
  agent, no LLM. INDEPENDENT of ``ENSEMBLE_METRICS_ENABLED``.
* **evaluator** — in-process. Decides on the TRUE ratio
  ``used/size`` (root-reserved-inclusive — NEVER df's Use% ceiling)
  AND on available bytes. The two-sample rule is MANDATORY: a
  sustained breach requires >= 2 samples ALL >= threshold spanning
  >= ``limits.disk_watchdog_sustain_s``. A sustained verdict MINTS a
  one-shot capability token — the only key that can open actuation.
* **fences** — rule 6 (at most ONE reclaim lane per 24 h per
  population, KIND-AGNOSTIC — any kind's live anchor bars a second
  lane on the same population; anchored AT DISPATCH time, DB-backed
  via ``disk_watchdog_lane_anchor``) and rule 3 (cross-project
  in-flight census by the TYPED ``kind=`` token, read in-process).
* **actuation** — the daemon-side dispatcher. Target agent by kind
  (``disk-cleanup`` → maintenancer, fallback ari; ``worktree-reclaim``
  → giter; ``stage-tree`` → giter, fallback ari). The commission carries the class-admissibility fence text
  VERBATIM and ENDS with the bare typed token as the final non-empty
  line. The anchor row is written at the dispatch moment; a PROVABLY
  failed enqueue voids the reservation, while an enqueue cancelled
  after entry is UNKNOWN and the reservation is LEFT STANDING (D3).
* **alerts** — anomaly ledger (``emit_lane_anomaly`` → the anomaly
  service) + room post (the global system room) + every subscribed
  watcher; each emission persists a ``disk_watchdog_alert`` row.
* **liveness** — three gauges published UNCONDITIONALLY (regardless
  of ``ENSEMBLE_METRICS_ENABLED``): ``ensemble_disk_watchdog_up``,
  ``ensemble_disk_watchdog_last_sample_age_seconds``,
  ``ensemble_disk_watchdog_sustained_breach``. The hourly backstop
  schedule reads the breach gauge through
  ``daemon/services/schedule_condition.py``.

EMPEROR RULING K4(a) — BINDING (2026-12-13)
===========================================

THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch.
The CLI detector is suppress-only: it may refuse a run, it may never authorise one.

Concretely, in THIS package:

1. The sampler/evaluator/trigger read the dispatch ledger IN-PROCESS
   through the daemon's own repositories + pool (``manager.engine``).
   NO shell DSN, NO ``--allow-db``, NO subprocess census anywhere.
2. The CLI detector (``scripts/maintenance/run_disk_inflight_detector.sh``
   / ``disk_inflight_detector.py``) is NEVER handed a live DB name and
   NEVER invoked from this service. Its degraded mode is SUPPRESS-ONLY.
3. No new credential/role is minted; nothing is added to the rotation
   surface.
4. If the in-process census cannot be built, that is a technical
   blocker REPORTED (alert) — never a reason to reach for a DSN. A
   census that is silent/unreadable is UNKNOWN, and UNKNOWN ⇒ REFUSE
   to dispatch.
5. Authorisation flows ONLY through the evaluator-minted capability
   token: ``actuation.dispatch_reclaim_lane(verdict, ...)`` verifies
   the verdict EXISTS, is EVALUATOR-ISSUED (the token is in the
   evaluator's live mint set — a hand-built verdict cannot carry a
   valid token), and is FRESH (TTL-bounded). Absent/forged/stale ⇒
   refused. The static pin tests forbid ``subprocess`` /
   ``disk_inflight_detector`` / ``--allow-db`` / DSN env names under
   this package.

Arming
======

``ENSEMBLE_DISK_WATCHDOG_ENABLED`` (default ON — the service is
critical; disabling requires an operator restart). The daemon wires
the service in ``daemon/api.py`` lifespan startup and stops/joins it
on shutdown. NOT an agent-cancellable schedule row; NOT a live
managed off-switch (no enable/disable managed key exists — a
``settings_set`` must never be able to kill it).

Import safety
=============

Importing this package has NO side effects: no thread is started, no
IO happens, nothing is registered. ``get_disk_watchdog()`` returns
``None`` until the lifespan arms the service (or ``None`` when the
arm env disables it).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # import-safe: type-only, never executed at runtime
    from .service import DiskWatchdogService

__all__ = ["get_disk_watchdog", "DiskWatchdogService", "set_disk_watchdog"]


def get_disk_watchdog() -> "DiskWatchdogService | None":
    """Return the armed disk-watchdog service, or ``None``.

    ``None`` means NOT ARMED (not started at lifespan, disabled by
    env, or the daemon has not booted the service). Tools treat
    ``None`` as the not-armed envelope — this function NEVER raises
    and NEVER starts anything.
    """
    from .service import get_disk_watchdog as _get

    return _get()


def set_disk_watchdog(service: "DiskWatchdogService | None") -> None:
    """Arm / disarm the module-global service handle (lifespan-only).

    Called by ``daemon/api.py`` at startup (armed) and shutdown
    (``None``). Not part of the tool surface.
    """
    from .service import set_disk_watchdog as _set

    _set(service)
