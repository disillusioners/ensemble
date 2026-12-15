"""The W7 CLUSTER (w7.py) — F26, the supersession family.

FIVE write-time counters for the chat-bound instance lifecycle's
supersession act (plan §6.2 M1–M5; adjudicated in decisions.md U-23:
"family F26 with band 256 — keep it"). There is NO pull adapter: every
counter is incremented at its act / fence / refusal site through the
lazy emit seams in :mod:`daemon.services.supersession`
(``emit_supersession_outcome`` / ``emit_handles_released`` /
``emit_refusal`` / ``emit_standing_duty_skip`` / ``emit_not_released``)
— the F24 write-time precedent (``w5.py``; stat-primary, no adapter).

THE METRICS
===========  ===================================================  =======  =============================  ============
metric                                                            kind      labels                        closed space
===========  ===================================================  =======  =============================  ============
``ensemble_instance_supersessions_total``                          counter  outcome (5)                     5
``ensemble_instance_supersede_handles_released_total``             counter  handle_kind (17)               17
``ensemble_instance_supersede_refusals_total``                     counter  surface (11)                   11
``ensemble_instance_supersede_skipped_total``                      counter  reason (1)                      1
``ensemble_instance_supersede_not_released_total``                 counter  handle_kind (17) × reason (2)  34
===========  ===================================================  =======  =============================  ============

Closed space **68** ≤ the declared band **256** (plan §6.2). The band
carries deliberate headroom: the M3 refusal-surface vocabulary is the
growth axis (every new SITE-fenced entry surface adds one value —
§6.2.1 REQUIRES the band to be re-declared in the same change as a
vocabulary growth, which is why 256 is a ceiling, not a measurement).

THE LABEL VOCABULARIES LIVE IN ``vocab.py`` (``SUPERSEDE_*``) —
derived by reference from their normative owners (the ledger outcomes,
the §4 release set, the §3.6 surface registry, the §5 skip reason).
AM-2 holds structurally: every declared label key carries its
``allowed_values`` set, so a value outside the closed set folds to the
reserved ``other`` and counts in
``ensemble_metrics_invalid_label_total{metric,label}`` — a producer
that grows a value must grow the vocabulary with it (the drift signal).

NAME LAYERING (plan §6.2 M4 — do not conflate)
----------------------------------------------
The M4 durable RECORD token is ``supersede_skipped_standing_duty``
(underscore, §6.3's durable-record surface); the EXPORTED metric is
``ensemble_instance_supersede_skipped_total{reason="standing_duty"}``.
The M5 record tokens (``supersede_not_released_rebound_to_other`` and
``supersede_not_released_skipped_protected``) are its label VALUES; the
metric is ``ensemble_instance_supersede_not_released_total``. Pins assert
the METRIC names, never the record tokens.

VOCABULARY GROWTH (2026-12-15 — the disk-watchdog merge composition)
--------------------------------------------------------------------
The M5 ``reason`` label grew from ONE value to TWO: the system-owned
skip decision (``supersede_not_released_skipped_protected``) joins the
re-bound value. The label space is CLOSED (AM-2): a value outside it
folds to the reserved ``other`` and counts an invalid label — the
skipped-protected decision would have been INVISIBLE in the counter.
The growth re-declares the closed space in the SAME change (§6.2.1's
rule): 51 → 68 (the M5 series space doubles with the second reason
value). The BAND stays 256 — it is a declared ceiling, not a
measurement.

THE MODULE'S IMPORT IS THE REGISTRATION
---------------------------------------
Same contract as w1–w6: importing this module registers the F26 metrics
through the WIRING registrar (``register_family_metric`` is the ONLY
registration path; AM-2/AM-3 structural), and the door discovers the
family from the registration-time metadata with no door edit.
:func:`register_w7_adapters` is the cluster's package-level entry point
(the ``__init__`` calls it beside the w1–w6 registrations); it wires NO
adapter (there is none) and makes a silent registration failure LOUD.
"""

from __future__ import annotations

from daemon.services.metrics_query.wiring import vocab
from daemon.services.metrics_query.wiring.registry import (
    register_family_metric,
    registered_family_metrics,
)

FAMILY_ID = "F26"

#: The cluster label. W1–W6 are taken (``wiring/__init__.py``; ``w5.py``
#: records that the W5 *cluster* label belongs to the decision overlay),
#: so the F26 wave file is ``w7.py`` / cluster ``W7``.
CLUSTER = "W7"

#: The pack verdict for this family — IN (registered, observable, no OUT
#: half: the supersession act is fully write-time).
VERDICT = "IN"

#: The seam anchor the pack's verdict row cites — the write-time emit
#: seams the act, the three gates and the reconcile fire.
SEAM_ANCHOR = (
    "daemon/services/supersession.py::emit_supersession_outcome / "
    "emit_handles_released / emit_refusal / emit_standing_duty_skip / "
    "emit_not_released (the write-time counter seams; no pull adapter)"
)

#: M1 — supersessions by outcome (the five ledger outcomes).
M1_METRIC_NAME = "ensemble_instance_supersessions_total"
#: M2 — handles released BY KIND (the §4 release set).
M2_METRIC_NAME = "ensemble_instance_supersede_handles_released_total"
#: M3 — refused revivals BY SURFACE (the §3.6 registry units).
M3_METRIC_NAME = "ensemble_instance_supersede_refusals_total"
#: M4 — standing-duty skips (the exported name; the record token is
#: ``supersede_skipped_standing_duty`` — the §6.2 name layering).
M4_METRIC_NAME = "ensemble_instance_supersede_skipped_total"
#: M5 — DECIDED non-releases (P5's TOCTOU re-bound arms, §4.5).
M5_METRIC_NAME = "ensemble_instance_supersede_not_released_total"

#: Every metric this cluster registers (the completion assertion's set).
F26_METRIC_NAMES: tuple[str, ...] = (
    M1_METRIC_NAME,
    M2_METRIC_NAME,
    M3_METRIC_NAME,
    M4_METRIC_NAME,
    M5_METRIC_NAME,
)


# ── the metric registrations (the import IS the registration) ─────────────

supersessions_total = register_family_metric(
    family=FAMILY_ID,
    cluster=CLUSTER,
    name=M1_METRIC_NAME,
    kind="counter",
    verdict=VERDICT,
    seam=SEAM_ANCHOR,
    label_keys=("outcome",),
    allowed_values={"outcome": vocab.SUPERSEDE_OUTCOMES},
    help=(
        "The number of supersession acts that SETTLED, by ledger "
        "outcome (previewed/pending/committed/refused/error — the "
        "instance_ops_audit vocabulary; previewed never fires for a "
        "supersede, the label space is a ceiling). The act-side truth "
        "is the instance_supersessions record + its ledger mirror."
    ),
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

handles_released_total = register_family_metric(
    family=FAMILY_ID,
    cluster=CLUSTER,
    name=M2_METRIC_NAME,
    kind="counter",
    verdict=VERDICT,
    seam=SEAM_ANCHOR,
    label_keys=("handle_kind",),
    allowed_values={"handle_kind": vocab.SUPERSEDE_HANDLE_KINDS},
    help=(
        "The number of instance-keyed handles RELEASED by a "
        "supersession, by handle kind (the §4 release set; 17 kinds "
        "including the park-tombstone clear). Only a receipt with "
        "status=released contributes; already_absent / suppressed / "
        "re-bound are not releases."
    ),
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

refusals_total = register_family_metric(
    family=FAMILY_ID,
    cluster=CLUSTER,
    name=M3_METRIC_NAME,
    kind="counter",
    verdict=VERDICT,
    seam=SEAM_ANCHOR,
    label_keys=("surface",),
    allowed_values={"surface": vocab.SUPERSEDE_REFUSAL_SURFACES},
    help=(
        "The number of superseded-target refusals (and fence read "
        "failures) by the surface that refused: the three shared "
        "gates (G1 enqueue prelude / G2 turn funnel / G3 manager "
        "revive) and the SITE-fenced entry surfaces, labelled by "
        "their §3.6 registry surface_id."
    ),
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

skipped_total = register_family_metric(
    family=FAMILY_ID,
    cluster=CLUSTER,
    name=M4_METRIC_NAME,
    kind="counter",
    verdict=VERDICT,
    seam=SEAM_ANCHOR,
    label_keys=("reason",),
    allowed_values={"reason": vocab.SUPERSEDE_SKIP_REASONS},
    help=(
        "The number of supersessions DECIDED and deliberately NOT "
        "performed, by reason (standing_duty: the predecessor is "
        "armed and stays alive; the durable record token is "
        "supersede_skipped_standing_duty). A skip is a committed "
        "non-act, never a refusal and never an error."
    ),
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

not_released_total = register_family_metric(
    family=FAMILY_ID,
    cluster=CLUSTER,
    name=M5_METRIC_NAME,
    kind="counter",
    verdict=VERDICT,
    seam=SEAM_ANCHOR,
    label_keys=("handle_kind", "reason"),
    allowed_values={
        "handle_kind": vocab.SUPERSEDE_HANDLE_KINDS,
        "reason": vocab.SUPERSEDE_NOT_RELEASED_REASONS,
    },
    help=(
        "The number of DECIDED non-releases during a supersession, by "
        "handle kind and reason (supersede_not_released_rebound_to_other: "
        "the arm/watch was re-bound to another live instance by the "
        "time the release set ran — a TOCTOU outcome, never an error; "
        "supersede_not_released_skipped_protected: the arm/watch is "
        "system-owned, so the release SKIPPED it and left it armed)."
    ),
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)


def register_w7_adapters() -> None:
    """The W7 cluster's entry point — registration happened at import.

    F26 is WRITE-TIME (plan §6.2): the module-level
    ``register_family_metric`` calls ARE the registration and there is
    NO pull adapter to wire (the emit seams resolve the counters by name
    from the wiring registry at call time). This hook keeps the
    one-shape-per-cluster contract of ``wiring/__init__.py`` and turns a
    silent registration failure into an import-time error (every F26
    metric MUST be present in the registry after this module's import).
    """
    present = {metric.name for metric in registered_family_metrics()}
    missing = [name for name in F26_METRIC_NAMES if name not in present]
    if missing:
        raise RuntimeError(
            "F26 registration incomplete — missing metrics: "
            + ", ".join(missing)
        )


__all__ = [
    "CLUSTER",
    "F26_METRIC_NAMES",
    "FAMILY_ID",
    "M1_METRIC_NAME",
    "M2_METRIC_NAME",
    "M3_METRIC_NAME",
    "M4_METRIC_NAME",
    "M5_METRIC_NAME",
    "SEAM_ANCHOR",
    "VERDICT",
    "handles_released_total",
    "not_released_total",
    "refusals_total",
    "register_w7_adapters",
    "skipped_total",
    "supersessions_total",
]
