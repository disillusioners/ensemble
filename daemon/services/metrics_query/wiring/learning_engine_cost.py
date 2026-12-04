"""The learning-engine COST family — ``learning_engine_cost`` (P3 T3.5, D3.8–D3.10).

ONE family, ONE metric, ONE pull adapter, reading the M1 token ledger
(``llm_token_ledger``) through the lane rollup's GLOBAL per-site read
(``daemon/services/learning_engine/lane_rollup.py``).

THE PUBLISH PATH IS PULL (D3.8)
--------------------------------
``adapt_learning_engine_cost`` copies the ``adapt_f23`` shape: resolve
the sources, early-return on no DSN, ONE one-shot connection per tick
CLOSED inside the tick, every value ``int()``-guarded, the RAW value
handed to ``.set(value, **labels)``. A PULL adapter consults NO gate, so
the family reads LIVE with ``limits.metrics_enabled=false`` and no DB
override — this module flips NOTHING (D3.10). The census and the
exposition body are not touched, not imported, not called.

ABSENT ≠ ZERO (D5.3)
--------------------
A site with NO ledger rows is ABSENT from the wire, never ``0``: the
ledger records only the ELEVEN in-scope LLM-call sites (D3.2), so a
``0`` would read as "this site cost nothing" — the S4 false-dark shape.
With the engine DORMANT and the sink disarmed (D3.3's per-boot boolean)
the ledger is empty and the family renders NO series until the first
row lands. A site whose every row is ``usage_missing`` is absent too
(no token count was recorded).

TIER-3 DISCIPLINE (D3.9 / AMD-1 / AMD-14 — the same-change rule)
-----------------------------------------------------------------
* ``label_keys`` + ``allowed_values`` are DECLARED here, in the SAME
  change as the emitter: the label dimension is ``site`` and its closed
  value set is the ELEVEN labels of phase3-plan.md §3.1 (in table
  order). The family id, the metric name and the label vocabulary are a
  PROPOSAL — §8.1's coordination with lane ``31e4523e`` was not
  reachable from this lane; the vocabulary SHAPE (prefix ``ensemble_``,
  cluster ``W5`` mirroring ``decision_overlay``, one closed label
  dimension) follows the plan's own proposal.
* KIND-NAMING: the metric is a COUNTER over stored rows (the F23
  precedent — ``kind=counter`` so the wire derives ``monotonic``) and
  therefore carries ``_total``; the help text says the value is a
  stored-row SUM that retention can LOWER, and a LOWER BOUND (11 of 30
  emission points).
* COMPLETENESS PIN: ``completeness_gaps`` compares the declared
  ``allowed_values`` cross-product against the served label sets; the
  unit pack asserts the fixture's eleven sites are fully served and
  that a dropped site is RED.
* BAND: ``FAMILY_SERIES_BANDS["learning_engine_cost"] == 11`` — the
  closed label space (11 sites × 1 metric) with ZERO headroom, the F23
  convention: a vocabulary extension MUST re-declare the band in the
  SAME change as ``SITES``.
* An invalid label value is counted by the REGISTRY
  (``ensemble_metrics_invalid_label_total``) — the adapter passes the
  RAW stored token and never pre-folds (AM-2d).

DORMANT: nothing here attaches a job or imports the engine; the rollup
module is imported LAZILY inside the tick so the wiring package's import
graph stays free of the learning-engine package (and of sqlalchemy —
the AM-11 pin forbids the import string in every wiring module).
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from daemon.services.metrics_query.wiring import db
from daemon.services.metrics_query.wiring.registry import (
    PullAdapter,
    register_family_metric,
    register_pull_adapter,
)
from daemon.services.metrics_query.wiring.sources import current_sources

#: The family id (the adjudication census's key) — a PROPOSAL (§8.1).
FAMILY_ID = "learning_engine_cost"

#: The wiring cluster — W5, mirroring ``decision_overlay`` (§8.1).
CLUSTER = "W5"

#: The adjudication verdict — registered, observable, no OUT half.
VERDICT = "IN"

#: The seam anchor the adjudication verdict row cites.
SEAM_ANCHOR = (
    "llm_token_ledger (the M1 token ledger) + "
    "daemon/services/metrics_query/wiring/learning_engine_cost.py::"
    "adapt_learning_engine_cost (the PULL adapter over "
    "daemon/services/learning_engine/lane_rollup.py)"
)

#: The closed ``site`` vocabulary — the ELEVEN labels of phase3-plan.md
#: §3.1, in the table's order (D3.2). A PROPOSAL as the family's label
#: dimension: it is the only closed vocabulary the plan gives.
SITES: tuple[str, ...] = (
    "dispatch",
    "dispatch_heal_retry",
    "post_compaction",
    "post_compaction_heal_retry",
    "pre_terminal_repair",
    "summarizer_loop_repair",
    "watchover_check",
    "watchover_snapshot",
    "summarizer_compaction",
    "summarizer_symptom",
    "skill_selector",
)

#: The metric — a counter over stored rows, so it carries ``_total``.
METRIC_NAME = "ensemble_learning_engine_cost_tokens_total"

#: The one-shot connection's application name (an operator can see WHO
#: holds the backend).
APPLICATION_NAME = "ensemble-metrics-learning-engine-cost"


# ── the registration (the import IS the registration) ─────────────────────

cost_tokens_total = register_family_metric(
    family=FAMILY_ID,
    cluster=CLUSTER,
    name=METRIC_NAME,
    kind="counter",
    verdict=VERDICT,
    seam=SEAM_ANCHOR,
    label_keys=("site",),
    allowed_values={"site": SITES},
    help=(
        "Tokens RECORDED in llm_token_ledger per LLM-call site (a "
        "stored-row SUM of total_tokens, not a monotonic increment — "
        "retention can lower it; usage_missing rows add nothing). A "
        "LOWER BOUND, never a total: the ledger covers the 11 in-scope "
        "sites and excludes 19 emission points. A site with no recorded "
        "tokens is ABSENT, never 0."
    ),
    source_idiom="registry",
    durability="durable",
    cardinality_weight=1,
)


# ── the completeness pin (D3.9) ───────────────────────────────────────────


def completeness_gaps(
    served: Iterable[Mapping[str, str]],
    allowed_values: Mapping[str, Iterable[str]] | None = None,
) -> tuple[tuple[tuple[tuple[str, str], ...], ...], frozenset[tuple[tuple[str, str], ...]]]:
    """Compare the served label sets against the declared cross-product.

    Returns ``(missing, undeclared)``:

    * ``missing`` — every declared combination (the ``allowed_values``
      cross-product, in declaration order) that NO served line carries;
    * ``undeclared`` — every served line whose labels are not all inside
      the declared sets (or that use a label key the family did not
      declare).

    Tier-3 render SILENTLY OMITS a failing series and an omitted series
    surfaces nowhere — so this comparison is the only place a dropped or
    out-of-vocabulary site becomes visible. ``allowed_values`` defaults
    to the family's own declaration.
    """
    # ``None`` means "the family's own declaration"; an EMPTY mapping is
    # an empty declaration (and must not fall back to the default).
    declared = {"site": SITES} if allowed_values is None else allowed_values
    values = {
        str(key): tuple(str(v) for v in vals)
        for key, vals in declared.items()
    }
    expected: list[tuple[tuple[str, str], ...]] = [()]
    for key, vals in values.items():
        expected = [combo + ((key, val),) for combo in expected for val in vals]
    expected_set = set(expected)
    served_set: set[tuple[tuple[str, str], ...]] = set()
    undeclared: set[tuple[tuple[str, str], ...]] = set()
    for labels in served:
        key = tuple(sorted((str(k), str(v)) for k, v in labels.items()))
        served_set.add(key)
        if key not in expected_set:
            undeclared.add(key)
    missing = tuple(combo for combo in expected if combo not in served_set)
    return missing, frozenset(undeclared)


def served_sites(metric: Any = None) -> tuple[Mapping[str, str], ...]:
    """The label sets the family's metric currently SERVES (one per
    published series) — the input of :func:`completeness_gaps`."""
    target = metric if metric is not None else cost_tokens_total
    snapshot = target.published_snapshot() or {}
    return tuple(dict(label_key) for label_key in snapshot)


# ── the PULL adapter ──────────────────────────────────────────────────────


def adapt_learning_engine_cost(sampler: Any) -> None:
    """``learning_engine_cost`` — the M1 ledger's GLOBAL per-site tokens.

    The house pull-adapter shape (``adapt_f23``): resolve the sources,
    early-return on no DSN, ONE one-shot connection per tick CLOSED
    inside the tick, every value ``int()``-guarded, the RAW stored
    token handed to ``.set()`` (the registry folds — AM-2d). The rollup
    is imported LAZILY: the wiring package must not import the
    learning-engine package (or sqlalchemy) at module level.
    """
    sources = current_sources()
    if not sources.dsn:
        return
    from daemon.services.learning_engine import lane_rollup  # LAZY (see docstring)

    with db.one_shot(
        sources.dsn,
        application_name=APPLICATION_NAME,
        connect=sources.db_connect,
    ) as conn:
        if conn is None:
            return
        by_site = lane_rollup.global_tokens_by_site(conn)
    for site, totals in sorted(by_site.items()):
        raw = totals.get("tokens")
        if raw is None:
            # Every row of this site is usage_missing — nothing was
            # measured; absent, never 0.
            continue
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        cost_tokens_total.set(value, site=str(site))


def register_learning_engine_adapters() -> tuple[PullAdapter, ...]:
    """Register the family's pull adapter (the sampler's stage A)."""
    adapters: tuple[tuple[str, PullAdapter], ...] = (
        (FAMILY_ID, adapt_learning_engine_cost),
    )
    for family, adapter in adapters:
        register_pull_adapter(family, adapter)
    return tuple(adapter for _family, adapter in adapters)


__all__ = [
    "APPLICATION_NAME",
    "CLUSTER",
    "FAMILY_ID",
    "METRIC_NAME",
    "SITES",
    "SEAM_ANCHOR",
    "VERDICT",
    "adapt_learning_engine_cost",
    "completeness_gaps",
    "cost_tokens_total",
    "register_learning_engine_adapters",
    "served_sites",
]
