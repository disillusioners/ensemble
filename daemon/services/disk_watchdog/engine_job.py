"""``disk_watchdog.engine_job`` — the engine-core OBSERVABILITY JobSpec.

Registers a self-describing engine-core JobSpec (ServiceMeta:
``service_tag="disk_watchdog"``, ``category="disk"``, ``module_info``,
``metadata``) for OBSERVABILITY. The spec is an OBSERVER: NO executor
is attached (JobSpec carries no ``execute_fn`` by construction — the
strongest dormancy gate), so the engine can never dispatch it.

DO NOT FLIP ``ENSEMBLE_ENGINE_SHADOW_MODE`` (default true): executing a
new job through the engine core would require flipping the GLOBAL
shadow mode — which would ALSO activate husk-recovery. That flip is
OUT OF SCOPE (wi-942c1844 gap): the spec stays registered/observable
and THE LIFESPAN SERVICE DOES THE ACTUAL WORK. The gap is stated in
the metadata (``execution: "lifespan_service"``) so an operator reads
the true ownership off the row.

Registration happens in ``daemon/api.py``'s engine boot block (the
husk-recovery registration-pass shape): a dedicated deadlined pass
that fail-softs — a registration failure logs and boot CONTINUES.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: The stable ops slug (the engine_jobs registry identity — D1.4).
JOB_ID = "disk-watchdog"
SERVICE_TAG = "disk_watchdog"
CATEGORY = "disk"
MODULE_INFO = "daemon.services.disk_watchdog"

#: Observability cadence: the spec re-registers nothing at runtime; the
#: interval mirrors the DEFAULT sample cadence so the row's cadence
#: column is honest about the service's tick shape.
OBSERVABILITY_INTERVAL_S = 60


def _liveness_roster():
    """The ONE truth for the published surface — derived lazily to
    keep this module import-safe/cycle-free (liveness imports nothing
    from engine_job)."""
    from daemon.services.disk_watchdog import liveness

    return liveness.METRIC_ROSTER


def build_disk_watchdog_spec():
    """Build the self-describing observer JobSpec (no executor).

    Import-safe and cycle-free: the engine spec import is LAZY (the
    husk-recovery precedent — the engine package imports nothing from
    this one at module load).
    """
    from daemon.services.engine.spec import IntervalTrigger, JobSpec, ServiceMeta

    meta = ServiceMeta(
        service_tag=SERVICE_TAG,
        category=CATEGORY,
        service_name="disk-watchdog",
        module_info=MODULE_INFO,
        description=(
            "System disk watchdog — OBSERVABILITY registration only. "
            "The lifespan service (sampler→evaluator→fences→actuation→"
            "alerts) does the actual work; NO executor is attached."
        ),
        metadata={
            "observer": True,
            "engine_native": False,
            "legacy_owner": None,
            "acts": [],
            # wi-942c1844 GAP (stated, not hidden): engine execution of a
            # NEW job would require flipping GLOBAL ENSEMBLE_ENGINE_SHADOW_MODE
            # (which would also activate husk-recovery) — NOT done. The
            # lifespan service owns execution.
            "execution": "lifespan_service",
            "gap_note": (
                "engine shadow mode NOT flipped (global flip would also "
                "activate husk-recovery); spec is registered/observable "
                "only — wi-942c1844"
            ),
            "arm_env": "ENSEMBLE_DISK_WATCHDOG_ENABLED",
            "gauges": list(_liveness_roster()),
            "authoriser_rule": (
                "THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a "
                "reclaim dispatch; the CLI detector is suppress-only"
            ),
        },
    )
    spec = JobSpec(
        id=JOB_ID,
        meta=meta,
        trigger=IntervalTrigger(
            seconds=OBSERVABILITY_INTERVAL_S,
            first_tick_kind="delayed",
            first_tick_offset_seconds=120,
        ),
        max_runtime_s=30.0,
        timeout_policy="cancel",
        concurrency_class="DB_OFFLOAD",
        priority=5,
        retry_max=0,
        kill_switch_key="ENSEMBLE_DISK_WATCHDOG_ENABLED",
    )
    return spec
