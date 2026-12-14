"""The P4 WIRING MODULE — the pull adapters over the 16 adjudicated families.

The Phase-2 sampler's stage A calls these adapters once per tick.  Each
adapter READS an existing producer's already-computed value and writes
it into the registry (AD3, strict): no producer module grows a new
observe/inc call at a module site, with ONE exception — the F7 bytes
call site (``daemon/persistence.py``), where an EXISTING observe gains a
REAL value.

THE CLUSTERS
-------------------
* **W1** — F0.3 · F1 · F3 · F4 · F5 · F6
* **W2** — F7 · F8 · F9 · F10 · F11 · F12 · F13
* **W3** — F17 · F18 · F21
* **W4** — F23 (the nest-anomaly family — three pull-fed aggregates
  plus two WRITE-TIME process counters the anomaly service
  increments at its refusal/suppression points through a lazy
  import of ``w4``'s module-level handles)
* **W5** — F24 (the tool-usage family — one WRITE-TIME counter the
  phase-1 observation tap feeds through ``w5``'s registered sink;
  NO pull adapter — stat-primary)
* **W6** — F25 (the host-resource family — 16 pull-fed gauges over
  disk / memory / swap / load / cpu / PSI, ``w6.py``)
* **W7** — F26 (the supersession family — five WRITE-TIME counters the
  chat-bound-lifecycle supersession act, its three fence gates and the
  reconcile feed through ``supersession.py``'s lazy emit seams;
  NO pull adapter — stat-primary, ``w7.py``)

F2 is NOT here (the value ruling, AM-25 / LR-2) and neither are the F21
phase families (AD4(b) / D-4).

THE MODULE'S IMPORT IS THE REGISTRATION
----------------------------------------
Importing this package registers the phase's families in the metric
registry — the door discovers them from the registration-time metadata
(AM-3), so no door edit is needed when a family is added.  The sampler
imports it LAZILY (inside its constructor) so the import graph stays
acyclic.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

from daemon.services.metrics_query.wiring.accumulate import DeltaAccumulator
from daemon.services.metrics_query.wiring.registry import (
    FAMILY_SPECS,
    FamilySpec,
    PullAdapter,
    family_metric_names,
    pull_adapters,
    register_family_metric,
    register_pull_adapter,
    registered_families,
    registered_family_metrics,
)
from daemon.services.metrics_query.wiring.sources import (
    WiringSources,
    bind_sources,
    current_sources,
    unbind_sources,
)
from daemon.services.metrics_query.wiring import vocab  # noqa: F401  (the vocab surface)
from daemon.services.metrics_query.wiring.w1 import register_w1_adapters
from daemon.services.metrics_query.wiring.w2 import register_w2_adapters
from daemon.services.metrics_query.wiring.w3 import register_w3_adapters
from daemon.services.metrics_query.wiring.w4 import register_w4_adapters
from daemon.services.metrics_query.wiring.w5 import register_w5_adapters
from daemon.services.metrics_query.wiring.w6 import register_w6_adapters
from daemon.services.metrics_query.wiring.w7 import register_w7_adapters

register_w1_adapters()
register_w2_adapters()
register_w3_adapters()
register_w4_adapters()
register_w5_adapters()
register_w6_adapters()
register_w7_adapters()

try:
    from daemon.services.metrics_query.alerting.adapter import (
        register_alert_adapter,
    )

    register_alert_adapter()
except Exception:  # noqa: BLE001 — the alert seam must never disable the families
    logger.warning(
        "metrics wiring: alert adapter registration failed", exc_info=True
    )


def default_adapters() -> tuple[PullAdapter, ...]:
    """The pull adapters the sampler's stage A runs each tick."""
    return pull_adapters()


__all__ = [
    "DeltaAccumulator",
    "FAMILY_SPECS",
    "FamilySpec",
    "PullAdapter",
    "WiringSources",
    "bind_sources",
    "current_sources",
    "default_adapters",
    "family_metric_names",
    "pull_adapters",
    "register_family_metric",
    "register_pull_adapter",
    "registered_families",
    "registered_family_metrics",
    "unbind_sources",
]
