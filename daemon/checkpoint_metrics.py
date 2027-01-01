"""Canonical metrics registry for v2 (metrics-collection P0, T4/T6).

This module started as the minimal internal collector that exposed two
legacy metrics (``message_api_checkpoint_list_total`` and
``message_api_saver_op_latency_seconds``).  The v2 metrics-collection
plan generalises it into **the** daemon-side registry: every metric
family in the catalog is registered here and rendered by
:func:`render_metrics` in Prometheus **classic** text exposition format.

Design constraints (plan: ``metric-catalog.md`` §0.2/§0.5, ``§8``;
``architecture-recommendation.md`` §1.3/§2.1-§2.4):

* **No dependency.** stdlib only — no ``prometheus_client``, no OTel, no
  new PyInstaller surface.
* **Per-metric locks only.** There is deliberately NO registry-level
  lock: one wedged writer must not stall every family.
* **Render never blocks.** The renderer uses a non-blocking
  try-acquire (bounded wait, 50 ms per family, 250 ms for the whole
  render).  When the lock is acquired the render serves the CURRENT
  state (the lock makes it a consistent snapshot); on contention it
  serves the last published snapshot and emits
  ``# <family> unavailable: lock_contended``.
* **Copy-on-publish.** Writers update their own family's state under
  their own short lock and flip a dirty flag (O(1)); the O(series)
  snapshot copy happens at most once per publisher cadence window
  (``set_publisher_cadence_provider``), never per increment.  The
  published pointer is the contention fallback, so its staleness is
  bounded by the cadence window (≤ N seconds).
* **Non-cumulative bucket storage.** ``Histogram.observe`` touches a
  single bucket (O(log B) via ``bisect``) instead of scanning every
  bucket (O(B)); the cumulative series is accumulated at render time.
  The rendered output for a given set of observations is identical to
  the pre-generalisation implementation.
* **Three-tier never-exported enforcement** (catalog §0.5):
  1. registration-time enum pin — a wrong label *key* raises;
  2. observe-time reserved bucket — a wrong label *value* folds to
     ``other`` and is counted in
     ``ensemble_metrics_invalid_label_total{metric,label}``;
  3. render-time allowlist predicate — per-family label-name
     allowlist + per-label value membership (defence in depth).
* **Hard cardinality cap** — an observation that would exceed the cap
  is *rejected*, not warned.  The check-then-increment happens inside
  the metric's own lock (no TOCTOU) and the rejection is counted in
  ``ensemble_metrics_cap_rejected_total{metric}`` within the same
  critical section.

Alias mechanics (catalog §0.3, "one measurement, one name"): the two
legacy metric names are re-registered under canonical ``ensemble_*``
names and ride along as **one-release deprecated aliases** — a second
exposition of the SAME series, never a second measurement.  The alias
is registered at registry-construction time (cold start still emits
it) and logs one deprecation line per process at first emission.

* No external dependency.
* Thread-safe under ``asyncio`` (each accessor takes the lock).
* Test-pinnable: tests can reset the registry between runs and
  assert exact counts / bucket observations without HTTP scraping.
* Render-able: ``render_metrics()`` emits the Prometheus text-exposition
  format. It is served over HTTP by ``GET /api/metrics``
  (``daemon/routers/metrics.py`` — a minimal single-endpoint wiring;
  there is NO Prometheus client dependency and NO scrape framework).

Read instrumentation (plan Track-1 item 4). The registry also carries
the checkpoint READ surface: ``checkpoint_read_ops_total`` /
``checkpoint_read_rows_total`` / ``checkpoint_read_bytes_total`` /
``checkpoint_read_size_bucket_hits_total`` (labeled by op) and the
``checkpoint_read_size_bytes`` histogram (log2 buckets, 64 KiB → 8 MiB),
plus ``checkpoint_read_measurement_errors_total`` — the FAIL-OPEN
tripwire: the measurement never breaks a read, so that counter is the
only signal that the instrumentation itself broke. The measurement seam
lives in ``daemon/checkpoint_adapter.py`` (the saver retry proxy).
Item 6 adds the leak-signal CONSUMER counter
``checkpoint_leak_signal_total`` (plan Track-1 item 6): the readiness
leak predicate had an emission but no consumer — this is the alertable
tally, consumed by ``daemon/services/readiness.py`` (fail-open).

Lifecycle / C-14 compliance. Every accessor path is ``except Exception:``
or narrower — NEVER ``except BaseException:`` (CancelledError must
propagate on Python 3.13; per ``daemon/services/message_tap.py:146-220``
containment rule and requirements.md C-14). The metric surface is a
side-effect of the saver-op callsite, NOT a control-flow point; a
counter-collect failure must not abort the saver op.

Compatibility. The module exposes module-level singletons
(``checkpoint_list_total``, ``saver_op_latency_seconds`` and the
checkpoint-read surface below) so call sites and tests import them by
name — no global registration dance.
A ``reset_for_tests()`` function clears all metrics; tests that need
isolation call it in their own setup / fixture.

Legacy module-level singletons (``checkpoint_list_total``,
``saver_op_latency_seconds``) are preserved because
``daemon/checkpoint_perf.py`` imports them — the collectors stay wired.
"""

from __future__ import annotations

import bisect
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

logger = logging.getLogger("daemon.checkpoint_metrics")

# ─── Canonical name rules (catalog §0.5) ────────────────────────────────────

_NAME_RE = re.compile(r"^ensemble_[a-z0-9_]+$")

#: The legacy names are *alias-only*: they violate the canonical name
#: rule on purpose and are never registered as canonical metrics.
LEGACY_ALIAS_NAMES: frozenset[str] = frozenset(
    {"message_api_checkpoint_list_total", "message_api_saver_op_latency_seconds"}
)

#: Characters that may never appear in a label value (they would break
#: the text exposition format).
_ILLEGAL_LABEL_CHARS: tuple[str, ...] = ('=', ',', '"', "\n")

#: The reserved residual a wrong label value folds to.
RESERVED_LABEL_VALUE = "other"


# ─── Publisher cadence / cardinality cap providers (R-m5, R-m3) ──────────────

DEFAULT_PUBLISHER_CADENCE_SECONDS = 15.0
DEFAULT_CARDINALITY_CAP = 2000

#: The per-family try-acquire budget of a render (milliseconds) and the
#: render-wide budget (seconds).  The per-family budget bounds one
#: contended family; the render-wide budget bounds the WHOLE scrape so
#: many contended families can never stretch it (RK-5: the render never
#: blocks).
RENDER_TRY_ACQUIRE_SECONDS = 0.05
RENDER_TOTAL_BUDGET_SECONDS = 0.25

def _default_publisher_cadence_provider() -> float:
    """The default publisher cadence (15 s — the scrape-interval hint)."""
    return DEFAULT_PUBLISHER_CADENCE_SECONDS


def _default_cardinality_cap_provider() -> int:
    """The default hard cardinality cap (2000 series per metric)."""
    return DEFAULT_CARDINALITY_CAP


_publisher_cadence_provider: Callable[[], float] = _default_publisher_cadence_provider
_cardinality_cap_provider: Callable[[], int] = _default_cardinality_cap_provider


def set_publisher_cadence_provider(fn: Callable[[], float]) -> None:
    """Install the publisher-cadence provider (seconds between publishes).

    The parallel P0 coder wires the managed key
    ``limits.metrics_scrape_interval_hint_s`` here at boot.  The default
    provider returns :data:`DEFAULT_PUBLISHER_CADENCE_SECONDS` (15.0).
    """
    global _publisher_cadence_provider
    _publisher_cadence_provider = fn


def set_cardinality_cap_provider(fn: Callable[[], int]) -> None:
    """Install the hard cardinality-cap provider (max series per metric)."""
    global _cardinality_cap_provider
    _cardinality_cap_provider = fn


def _publisher_cadence() -> float:
    try:
        value = float(_publisher_cadence_provider())
    except Exception:  # pragma: no cover - provider misbehaviour must not break metrics
        return DEFAULT_PUBLISHER_CADENCE_SECONDS
    return value if value >= 0 else DEFAULT_PUBLISHER_CADENCE_SECONDS


def publisher_cadence() -> float:
    """The PUBLIC publisher cadence (AM-15).

    The cadence is LIVE-adjustable (the managed scrape-interval hint),
    so a reader that reports the OBSERVED effective spacing must read
    it LIVE — reading it once at boot would pin a stale value.  This
    is the public face of the private ``_publisher_cadence``.
    """
    return _publisher_cadence()


def _cardinality_cap() -> int:
    try:
        value = int(_cardinality_cap_provider())
    except Exception:  # pragma: no cover
        return DEFAULT_CARDINALITY_CAP
    return value if value >= 0 else DEFAULT_CARDINALITY_CAP


# ─── Vocabulary version marker (F0.4) ───────────────────────────────────────

#: The frozen vocabulary version.  Any change to a frozen vocabulary set
#: bumps this integer (the F0.4/A24 bump contract).
#:
#: **6** (memoir-store-v1 lane, MERGED 2026-11-06 on the nest-anomaly lineage)
#: — the TOOL-CATEGORY vocabulary gained the ``memoir`` privileged category
#: (#19), so the frozen label set changed and the bump contract requires the
#: marker to move (5 -> 6).  The nest-anomaly-report lane had already moved
#: 3 -> 4 (``nest-report``) and 4 -> 5 (``nest-report-read``); the merge of
#: the two lineages lands at 6 because the derived label set carries ALL
#: THREE new categories.  The derived artifact
#: ``.agents/shared/metrics/tool-categories.json`` is REGENERATED from the
#: registry by the artifact pack's own generator mode
#: (``ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=<path>``) — never
#: hand-edited.  The F7 checkpoint ``op`` enum is UNCHANGED by these bumps
#: (its own vocabulary still reads ``{aget, other}``).
#:
#: **5** (nest-anomaly-report lane, 2026-11-05, Phase 3) — the
#: TOOL-CATEGORY vocabulary gained the ``nest-report-read`` PRIVILEGED
#: READ category, so the frozen label set changed and the bump contract
#: requires the marker to move (4 -> 5 in the lane's SECOND bump — the
#: 3 -> 4 move was the same lane's Phase-1 ``nest-report`` WRITE category;
#: two commits, never one 3 -> 5 jump).
#:
#: **4** (nest-anomaly-report lane, 2026-11-05) — the TOOL-CATEGORY
#: vocabulary gained the ``nest-report`` WRITE category (the lane's
#: Phase-1 registration, ``daemon/tools/_tool_registry.py``), so the
#: frozen label set changed and the bump contract requires the marker to
#: move.
#:
#: **3** (metrics-agent-tools lane, 2026-11-03) — the TOOL-CATEGORY
#: vocabulary gained the ``metrics-read`` privileged category (the lane's
#: Phase-2 registration, ``daemon/tools/_tool_registry.py``), so the
#: frozen label set changed and the bump contract requires the marker to
#: move.  The derived artifact ``.agents/shared/metrics/tool-categories.json``
#: is REGENERATED from the registry by the artifact pack's own generator
#: mode (``ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=<path>``) — never
#: hand-edited.  The F7 checkpoint ``op`` enum is UNCHANGED by this bump
#: (its own vocabulary still reads ``{aget, other}``).
#:
#: **2** (central-metrics-v1) — the F7 checkpoint ``op`` enum was narrowed
#: to the adjudicated observable set ``{aget, other}`` (plan flag D-7:
#: ``aget`` is the only observed producer; ``other`` is the reserved fold
#: target and MUST stay declarable or the fold target itself falls out of
#: the vocabulary).  The catalog's §14.4 row is amended in the ledger
#: phase.
#: **7** (prompt-reload, 2026-11-06) — the tool-category vocabulary gained
#: ``prompt-reload`` (privileged entry #20, ari-exactly), so the frozen
#: artifact label set grew 60 → 61 and the vocabulary version bumps with
#: the regeneration (F-1 trap class: the artifact and this constant move
#: in the SAME change).
#:
#: **8** (project-operating-knowledge Phase 1, 2026-11-07) — the
#: tool-category vocabulary gained the ``pok`` NON-privileged category
#: (the lane's Phase-1 registration, ``daemon/tools/_tool_registry.py``
#: CATEGORY_MODULES + ``daemon/tools/pok.py`` call site), so the frozen
#: artifact label set grew 61 → 62 and the vocabulary version bumps
#: with the regeneration (F-1 trap class: the artifact and this
#: constant move in the SAME change). D-1 drift note: the design docs
#: said "6→7 / 60→61" — BOTH were stale at implementation time
#: (prompt-reload 9fbb3ad46 had already consumed them); the numbers
#: were re-derived mechanically at this tree (checkpoint_metrics = 7,
#: artifact = 61/7 before this lane). The F7 checkpoint ``op`` enum is
#: UNCHANGED by this bump (its own vocabulary still reads
#: ``{aget, other}``).
#: **9** (prompt-assent, 2026-11-10) — the tool-category vocabulary
#: gained the ``prompt-assent`` PRIVILEGED category (entry #21, ari-
#: exactly), so the frozen artifact label set grew 62 → 63 and the
#: vocabulary version bumps with the regeneration (F-1 trap class: the
#: artifact and this constant move in the SAME change). D-1 drift note:
#: the design docs said "8→9 / 62→63" — the numbers were re-derived
#: mechanically at this tree (checkpoint_metrics = 8, artifact = 62/8
#: before this lane). The F7 checkpoint ``op`` enum is UNCHANGED by this
#: bump (its own vocabulary still reads ``{aget, other}``).
#: **10** (guideline-read-tool, 2026-11-13) — the tool-category
#: vocabulary gained the ``guidelines`` PRIVILEGED category (entry #22,
#: the FIRST privileged grant to a sonic agent), so the frozen artifact
#: label set grew 63 → 64 and the vocabulary version bumps with the
#: regeneration (F-1 trap class: the artifact and this constant move in
#: the SAME change). The F7 checkpoint ``op`` enum is UNCHANGED by this
#: bump (its own vocabulary still reads ``{aget, other}``).
#: **11** (group-chat, 2026-11-16) — the tool-category vocabulary gained
#: the ``room`` PRIVILEGED category (entry #23, the agent group-chat
#: surface: room_create / room_post / room_read / room_task_decision —
#: (``room_close`` joined LATER, in P6, with NO vocabulary bump — a new
#: VERB in an existing category adds no CATEGORY, so the category now
#: carries FIVE verbs) —
#: the FIRST grant to the video-team pilot quartet), so the frozen
#: artifact label set grew 65 → 66 and the vocabulary version bumps
#: WITH the regeneration (F-1 trap class: the artifact and this
#: constant move in the SAME change). The F7 checkpoint ``op`` enum is
#: UNCHANGED by this bump.
#: **12** (interactive-qa-live-views, 2026-12-12) — the
#: TOOL-CATEGORY vocabulary gained the ``view-qa`` PRIVILEGED category
#: (entry #24, ari-only; four factory-built tools
#: view_qa_publish / view_qa_answers / view_qa_notify /
#: view_qa_rotate_token), so the frozen label set changed and the bump
#: contract requires the marker to move (11 -> 12). The derived artifact
#: ``.agents/shared/metrics/tool-categories.json`` is REGENERATED from the
#: registry by the artifact pack's own generator mode
#: (``ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=<path>``) — never
#: hand-edited. The F7 checkpoint ``op`` enum is UNCHANGED by this bump
#: (its own vocabulary still reads ``{aget, other}``).
#: **13** (chat-bound instance lifecycle D13, 2026-12-13) — the
#: TOOL-CATEGORY vocabulary gained the ``supersession-census`` PRIVILEGED
#: category (entry #25, ari-EXACTLY; the ONE audited retire act
#: ``instance_retire``, whose READ census detector lives beside
#: never-dispatched-husk in the ``instance_read`` module), so the frozen
#: artifact label set grew 67 → 68 and the vocabulary version bumps WITH
#: the regeneration (F-1 trap class: the artifact and this constant move
#: in the SAME change). The derived artifact
#: ``.agents/shared/metrics/tool-categories.json`` is REGENERATED from the
#: registry by the artifact pack's own generator mode
#: (``ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=<path>``) — never
#: hand-edited. The F7 checkpoint ``op`` enum is UNCHANGED by this bump.
#: **14** (Empress_Love wave 3 Part 4, 2026-12-26) — the TOOL-CATEGORY
#: vocabulary gained TWO NON-privileged categories in the SAME change:
#: ``futurer-history`` (the futurer's OWN durable-history READ, the
#: read-only own-history category from the futurer overnight-sweep
#: wave 0 factory, ``daemon/tools/futurer_history.py``) and
#: ``futurer-sweep`` (the NON-privileged ari-only sweep-tick category
#: from Empress_Love wave 3 Part 4, ``daemon/tools/futurer_sweep_tools.py``)
#: — NEITHER is privileged (the privileged count stays 25), so the
#: frozen artifact label set grew 69 → 71 and the vocabulary version
#: bumps WITH the regeneration (F-1 trap class: the artifact and this
#: constant move in the SAME change). The derived artifact
#: ``.agents/shared/metrics/tool-categories.json`` is REGENERATED from
#: the registry by the artifact pack's own generator mode
#: (``ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=<path>``) — never
#: hand-edited. The F7 checkpoint ``op`` enum is UNCHANGED by this bump
#: (its own vocabulary still reads ``{aget, other}``).
#: **15** (v0.33.8 futurer consult-bundle cut, 2027-01-01) — the
#: TOOL-CATEGORY vocabulary gained ONE NON-privileged category:
#: ``futurer-bundle`` (the futurer consult's OWN evidence-bundle READ,
#: the ``futurer_bundle_read`` tool built by the
#: ``create_futurer_bundle_tools()`` factory in
#: ``daemon/tools/futurer_bundle.py``). The category is NON-privileged
#: (the privileged count stays 25 — it is NOT a member of
#: ``PRIVILEGED_TOOL_CATEGORIES``), so the frozen artifact label set grew
#: 71 → 72 and the vocabulary version bumps WITH the regeneration
#: (F-1 trap class: the artifact and this constant move in the SAME
#: change). The derived artifact
#: ``.agents/shared/metrics/tool-categories.json`` is REGENERATED from
#: the registry by the artifact pack's own generator mode
#: (``ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=<path>``) — never
#: hand-edited. The F7 checkpoint ``op`` enum is UNCHANGED by this bump
#: (its own vocabulary still reads ``{aget, other}``).
VOCABULARY_VERSION: int = 15


# ─── Registration-time family metadata (AM-3) ───────────────────────────────
#
# The query door serves a family catalog DERIVED FROM THE REGISTRY, so the
# family metadata has to live AT REGISTRATION — a second family table would
# force every onboarding wave to edit the door (breaking the incremental
# onboarding fence) and would serve zero families when the door lands.
#
# Every kwarg below is ADDITIVE with a DERIVED DEFAULT, so the 18 existing
# registrations keep rendering exactly as before.

#: Where a family's values come from.  ``registry`` = the in-process
#: registry (the default); ``postgres_census`` = the F6 census sampler
#: (a one-shot, non-pooled DB pull); ``wedge_capture`` = the F1/F3
#: wedge-capture families.
SOURCE_IDIOMS: frozenset[str] = frozenset(
    {"registry", "postgres_census", "wedge_capture"}
)

#: How durable a family's values are.  ``process`` = in-RAM, reset on
#: restart (the default — the registry's own semantics); ``durable`` = a
#: durable store behind the family.
DURABILITIES: frozenset[str] = frozenset({"process", "durable"})

#: The chart rendering mode of a series.  Counters render STEP and gauges
#: render LINEAR — a linear interpolation between counter samples would
#: assert values that were never observed (data honesty).
CHART_ROLES: frozenset[str] = frozenset({"line", "step"})

#: The chart-primary / stat-primary classification of a FAMILY (FR-C2).
FAMILY_ROLE_CHART = "chart"
FAMILY_ROLE_STAT = "stat"


# ─── Vocabulary freeze (T6, catalog §8 rule A1) ─────────────────────────────
#
# Every closed vocabulary is DERIVED FROM CODE, never hand-listed, and is
# pinned to its runtime source.  Each set below carries the exact source
# it was frozen from; ``tests/unit/persistence/test_checkpoint_metrics_vocabulary.py``
# re-derives every set from that source and fails when the frozen
# constant has drifted (the A1 cross-check).
#
# The constants are literals (not import-time derivations) for two
# reasons: (a) this module is a leaf imported by ``daemon.persistence``,
# so importing the repositories/services layer here would create an
# import cycle, and (b) a frozen set must be a stable value, not a
# value that changes with a code edit.  The cross-check test is what
# keeps them honest.

#: Instance status (10) — frozen from
#: ``daemon/repositories/instance/models.py`` → ``InstanceStatus``
#: (the enum's ``.value`` set).  No ``other`` residual: the enum is
#: exhaustive for the instance status axis.
INSTANCE_STATUS_VOCABULARY: frozenset[str] = frozenset(
    {
        "idle",
        "running",
        "waiting",
        "paused",
        "completed",
        "error",
        "terminated",
        "queued",
        "waiting_children",
        "failed",
    }
)

#: Sweep lane (15) — frozen from TWO code sources (a count that took
#: only the RDRS lanes would drop the standalone sweeps' series):
#:
#: 1. the eight RDRS lanes of
#:    ``daemon/services/report_delivery_recovery.py``, named by the
#:    ``report_delivery_recovery_lane_*`` kill-switch fields of
#:    ``daemon/config.py`` (``lane_<x>`` → ``rdrs_<x>``);
#: 2. the seven standalone sweep services that own a
#:    ``DEFAULT_*_INTERVAL_SECONDS`` constant in ``daemon/services/``
#:    (``<name>_sweep.py`` → ``<name>``): watch_reconcile,
#:    eligible_pending, stale_pause, orphan_watcher, job_lock,
#:    upgrade_journal, stale_running.
SWEEP_LANE_VOCABULARY: tuple[str, ...] = (
    # RDRS lanes (8)
    "rdrs_deferred",
    "rdrs_no_row_backstop",
    "rdrs_pending_age",
    "rdrs_recovery_retry",
    "rdrs_orphan",
    "rdrs_stuck_wake",
    "rdrs_mission_reconciliation",
    "rdrs_wc_orphan_detector",
    # standalone sweeps (7)
    "watch_reconcile",
    "eligible_pending",
    "stale_pause",
    "orphan_watcher",
    "job_lock",
    "upgrade_journal",
    "stale_running",
)
SWEEP_LANES = frozenset(SWEEP_LANE_VOCABULARY)

#: MCP roster (5) — frozen from the built-in MCP server registry
#: (``daemon/mcp/builtin_servers/__init__.py`` → the registered
#: definitions' ``name``: context7, plane, webfetch) plus the
#: user-created bucket (``custom``) and the reserved overflow bucket
#: (``other``).  User-created servers are NEVER named individually.
MCP_ROSTER_VOCABULARY: tuple[str, ...] = (
    "context7",
    "plane",
    "webfetch",
    "custom",
    "other",
)
MCP_ROSTER = frozenset(MCP_ROSTER_VOCABULARY)

#: Version-label policy (catalog open item OQ-3): the version label is
#: carried ONLY by the current-release gauge
#: (``ensemble_metrics_vocabulary_version``), never by any other series.
VERSION_LABEL_POLICY = "current-release gauge only"

# ─── Tool-category vocabulary (V-4 generated artifact) ─────────────────────
#
# The tool-category vocabulary is process-dependent and therefore NOT
# hand-listed: it is generated by ``tests/unit/tools/test_tool_category_artifact.py``
# into the committed artifact below, and the same test re-runs the
# generator and FAILS when the on-disk artifact drifts (the drift
# check).  The artifact is canonical; the prose number is not.

TOOL_CATEGORY_ARTIFACT_RELPATH = ".agents/shared/metrics/tool-categories.json"

#: The reserved overflow bucket — any category outside the derived set
#: folds here (catalog §8.6), so the cardinality is bounded by
#: (derived count + 1).
TOOL_CATEGORY_RESERVED = RESERVED_LABEL_VALUE


def _repo_root() -> Path:
    """The repository root (the directory that owns ``daemon/``)."""
    return Path(__file__).resolve().parents[1]


def tool_category_artifact_path() -> Path:
    """Absolute path of the committed tool-category artifact."""
    return _repo_root() / TOOL_CATEGORY_ARTIFACT_RELPATH


_TOOL_CATEGORY_CACHE: Optional[frozenset[str]] = None


def tool_category_vocabulary() -> frozenset[str]:
    """The frozen tool-category set (derived set + the reserved bucket).

    Reads the committed V-4 artifact.  When the artifact is absent the
    set is derived from the live tool registry; when that is
    unavailable too, the set is empty so every category folds to the
    reserved ``other`` bucket — the safe degradation (bounded
    cardinality, no drift).
    """
    global _TOOL_CATEGORY_CACHE
    if _TOOL_CATEGORY_CACHE is not None:
        return _TOOL_CATEGORY_CACHE
    categories: set[str] = set()
    try:
        import json

        path = tool_category_artifact_path()
        if path.is_file():
            payload = json.loads(path.read_text(encoding="utf-8"))
            for value in payload.get("categories", []):
                categories.add(str(value))
    except Exception:  # pragma: no cover - the artifact is optional at runtime
        categories = set()
    if not categories:
        # Degraded fallback: derive the category keys from the live tool
        # registry (lazy import — the registry imports this module
        # indirectly through daemon.persistence).
        categories = _derive_runtime_category_keys()
    _TOOL_CATEGORY_CACHE = frozenset(categories | {TOOL_CATEGORY_RESERVED})
    return _TOOL_CATEGORY_CACHE


def _derive_runtime_category_keys() -> set[str]:
    """The category keys the live tool registry knows (best effort)."""
    try:
        from daemon.tools import _tool_registry as registry

        keys = {str(key) for key in registry.CATEGORY_MODULES.keys()}
        for meta in registry._tool_metadata.values():
            category = meta.get("category")
            if category:
                keys.add(str(category))
        return keys
    except Exception:  # pragma: no cover - never break metrics on a registry error
        return set()


# ─── Bucket sets ────────────────────────────────────────────────────────────

#: Legacy default latency buckets (kept for compatibility).
DEFAULT_LATENCY_BUCKETS: tuple[float, ...] = (
    0.001, 0.0025, 0.005, 0.01, 0.025, 0.05,
    0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0,
)

#: Checkpoint op latency buckets (catalog §8.11) — the legacy set is
#: EXTENDED (not replaced) with 30/60/120/300 s so a 73-99 s read lands
#: in a finite bucket instead of collapsing into ``+Inf``.
CHECKPOINT_OP_BUCKETS: tuple[float, ...] = (
    0.001, 0.0025, 0.005, 0.01, 0.025, 0.05,
    0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0,
    30.0, 60.0, 120.0, 300.0,
)


# ─── Registry ───────────────────────────────────────────────────────────────

_METRICS: list["Metric"] = []
_METRICS_LOCK = threading.Lock()

_cap_metric: Optional["Metric"] = None
_invalid_metric: Optional["Metric"] = None


def _register(metric: "Metric") -> "Metric":
    with _METRICS_LOCK:
        _METRICS.append(metric)
    return metric


def registered_metrics() -> list["Metric"]:
    """Return the registered metric objects (test/diagnostic helper)."""
    with _METRICS_LOCK:
        return list(_METRICS)


def known_label_keys() -> frozenset[str]:
    """Every label key declared by a registered metric (closed enum)."""
    keys: set[str] = set()
    with _METRICS_LOCK:
        for metric in _METRICS:
            keys.update(metric.label_keys)
    return frozenset(keys)


def _validate_metric_name(name: str) -> None:
    if not isinstance(name, str) or not name:
        raise ValueError("metric name must be a non-empty string")
    if name in LEGACY_ALIAS_NAMES:
        return
    if not _NAME_RE.match(name):
        raise ValueError(
            f"metric name {name!r} is not canonical; canonical names match "
            f"^ensemble_[a-z0-9_]+$ (legacy names are alias-only)"
        )


def _normalize_allowed_values(
    allowed_values: Optional[Mapping[str, Iterable[str]]],
    label_keys: tuple[str, ...],
) -> dict[str, frozenset[str]]:
    if not allowed_values:
        return {}
    normalized: dict[str, frozenset[str]] = {}
    for key, values in allowed_values.items():
        if key not in label_keys:
            raise ValueError(
                f"allowed_values key {key!r} is not a declared label key "
                f"{list(label_keys)}"
            )
        normalized[key] = frozenset(str(v) for v in values)
    return normalized


def _label_key(labels: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
    return tuple(sorted((str(k), str(v)) for k, v in labels.items()))


def label_key(labels: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
    """The canonical series-identity serialization (AM-1).

    A series is ``(name, labels)`` and the labels are the complete
    discriminator.  This is the ONE canonical serialization of a label
    set — the door's label-aware selector, the ring's keys and any
    future watch-tool reference all speak it, so they can never
    disagree about which series a selector names.

    It is the PUBLIC face of the private ``_label_key``; the private
    name stays the internal implementation.
    """
    return _label_key(labels)


def _validate_family_metadata(
    field: str, value: str, allowed: frozenset[str]
) -> str:
    """Validate one registration-time family metadata value.

    The vocabularies are CLOSED (AM-3): an unknown value is a registration
    bug and fails LOUD at registration time, never silently at read time.
    """
    if value not in allowed:
        raise ValueError(
            f"{field}={value!r} is not a known value; expected one of "
            f"{sorted(allowed)}"
        )
    return value


def _validate_cardinality_weight(weight: int) -> int:
    """Validate the family's cardinality weight (a non-negative integer)."""
    if isinstance(weight, bool) or not isinstance(weight, int):
        raise ValueError(
            f"cardinality_weight must be an int; got {type(weight).__name__}"
        )
    if weight < 0:
        raise ValueError(f"cardinality_weight must be >= 0; got {weight}")
    return weight


class Metric:
    """A registered measurement object (counter / gauge / histogram).

    The object doubles as the *handle* the producers use::

        counter = register_counter("ensemble_x_total", label_keys=("outcome",))
        counter.inc(labels={"outcome": "ok"})

    Labels are accepted either as a mapping (``labels={...}``) or as
    keyword arguments (``outcome="ok"``) — the latter keeps the legacy
    ``saver_op_latency_seconds.observe(0.003, op="aget")`` call style
    working.
    """

    __slots__ = (
        "name",
        "kind",
        "label_keys",
        "allowed_values",
        "help",
        "buckets",
        "internal",
        "family",
        "source_idiom",
        "durability",
        "cardinality_weight",
        "chart_role",
        "_lock",
        "_series",
        "_dirty",
        "_published",
        "_last_publish",
        "_alias_names",
        "_dropped_logged",
    )

    def __init__(
        self,
        name: str,
        kind: str,
        label_keys: Iterable[str] = (),
        allowed_values: Optional[Mapping[str, Iterable[str]]] = None,
        help: str = "",
        buckets: Optional[Iterable[float]] = None,
        internal: bool = False,
        *,
        family: Optional[str] = None,
        source_idiom: str = "registry",
        durability: str = "process",
        cardinality_weight: int = 1,
        chart_role: Optional[str] = None,
    ) -> None:
        self.name = name
        self.kind = kind
        self.label_keys = tuple(label_keys)
        self.allowed_values = _normalize_allowed_values(allowed_values, self.label_keys)
        self.help = help or ""
        self.buckets = tuple(float(b) for b in buckets) if buckets is not None else None
        self.internal = internal
        # ── registration-time family metadata (AM-3) ──────────────────────
        # The DERIVED defaults keep the pre-existing registrations
        # untouched: a metric without an explicit family IS its own
        # family, and without an explicit chart role its rendering mode
        # follows its kind (counters STEP, everything else LINEAR).
        self.family = str(family) if family else name
        self.source_idiom = _validate_family_metadata(
            "source_idiom", source_idiom, SOURCE_IDIOMS
        )
        self.durability = _validate_family_metadata(
            "durability", durability, DURABILITIES
        )
        self.cardinality_weight = _validate_cardinality_weight(cardinality_weight)
        self.chart_role = (
            None
            if chart_role is None
            else _validate_family_metadata("chart_role", chart_role, CHART_ROLES)
        )
        self._lock = threading.Lock()
        self._series: dict[tuple[tuple[str, str], ...], dict[str, Any]] = {}
        self._dirty = False
        self._published: Optional[dict[tuple[tuple[str, str], ...], dict[str, Any]]] = None
        self._last_publish = 0.0
        self._alias_names: list[str] = []
        self._dropped_logged = False

    # ── introspection ───────────────────────────────────────────────────────

    @property
    def lock(self) -> threading.Lock:
        """The metric's own lock (per-metric locks only — no global lock)."""
        return self._lock

    @property
    def alias_names(self) -> list[str]:
        """Deprecated alias names exposed for this metric (alias-only)."""
        return list(self._alias_names)

    @alias_names.setter
    def alias_names(self, value: Iterable[str]) -> None:
        self._alias_names = [str(v) for v in value]

    def last_publish_monotonic(self) -> float:
        """The monotonic instant of the last publish (``0.0`` if never).

        The PUBLIC accessor for the publish age (AM-13).  The private
        ``_last_publish`` attribute is not an acceptable dependency for a
        reader — a reader that wants the age asks the metric.

        The value is in the ``time.monotonic()`` domain, so a reader
        computes the age with the SAME clock (``time.monotonic() - ts``).
        """
        return self._last_publish

    def effective_chart_role(self) -> str:
        """The chart rendering mode of this series (``line`` / ``step``).

        An EXPLICIT registration-time ``chart_role`` wins.  Otherwise the
        mode is DERIVED from the kind: a counter renders STEP (a linear
        interpolation between counter samples would assert values that
        were never observed), everything else renders LINEAR.
        """
        if self.chart_role is not None:
            return self.chart_role
        return "step" if self.kind == "counter" else "line"

    def is_chart_primary(self) -> bool:
        """Whether this metric DECLARES a chart role (FR-C2).

        A metric that never declared one is stat-primary (current value
        only) — the FR-C2 default.  The declaration, not the derived
        rendering mode, is what makes a family chart-primary.
        """
        return self.chart_role is not None

    def _empty_series(self) -> dict[str, Any]:
        if self.kind == "histogram":
            return {"count": 0, "sum": 0.0, "buckets": [0] * len(self.buckets or ())}
        if self.kind == "counter":
            return {"value": 0}
        return {"value": 0.0}

    # ── label handling (tiers 1 + 2) ────────────────────────────────────────

    def _merge_labels(
        self,
        labels: Optional[Mapping[str, str]],
        kwargs: Mapping[str, str],
    ) -> dict[str, str]:
        merged: dict[str, str] = {}
        if labels:
            merged.update({str(k): str(v) for k, v in labels.items()})
        if kwargs:
            merged.update({str(k): str(v) for k, v in kwargs.items()})
        unknown = set(merged) - set(self.label_keys)
        if unknown:
            raise KeyError(
                f"{self.kind} {self.name!r} got unknown label keys "
                f"{sorted(unknown)}; declared label_keys={self.label_keys}."
            )
        return merged

    def _fold_labels(self, labels: dict[str, str]) -> tuple[dict[str, str], list[str]]:
        """Tier 2 — fold illegal / disallowed values to ``other``.

        Returns the folded labels plus the list of label keys whose
        value was folded (each folded key is counted in
        ``ensemble_metrics_invalid_label_total{metric,label}``).
        """
        folded = dict(labels)
        invalid_keys: list[str] = []
        for key, value in list(folded.items()):
            illegal = any(ch in value for ch in _ILLEGAL_LABEL_CHARS)
            allowed = self.allowed_values.get(key)
            disallowed = allowed is not None and value not in allowed
            if illegal or disallowed:
                folded[key] = RESERVED_LABEL_VALUE
                invalid_keys.append(key)
        return folded, invalid_keys

    def _count_invalid_label(self, label_key: str) -> None:
        """Count a folded label value (called under the metric's own lock)."""
        metric = _invalid_metric
        if metric is None:
            return
        try:
            metric._inc_raw(1, {"metric": self.name, "label": label_key})
        except Exception:  # pragma: no cover
            return

    # ── internal, guard-free update path ───────────────────────────────────

    def _inc_raw(self, value: float = 1, labels: Optional[Mapping[str, str]] = None) -> None:
        """Update state without label validation or the cardinality cap.

        Used by the registry's own bookkeeping counters (F0.2) so the
        guard paths can never recurse into themselves.
        """
        merged = {str(k): str(v) for k, v in (labels or {}).items()}
        key = _label_key(merged)
        with self._lock:
            series = self._series.get(key)
            if series is None:
                series = self._empty_series()
                self._series[key] = series
            if self.kind == "histogram":
                series["count"] += 1
                series["sum"] += value
            else:
                series["value"] += value
            self._dirty = True
            self._maybe_publish_locked()

    def _set_raw(self, value: float, labels: Optional[Mapping[str, str]] = None) -> None:
        merged = {str(k): str(v) for k, v in (labels or {}).items()}
        key = _label_key(merged)
        with self._lock:
            series = self._series.get(key)
            if series is None:
                series = self._empty_series()
                self._series[key] = series
            series["value"] = value
            self._dirty = True
            self._maybe_publish_locked()

    # ── producer API ────────────────────────────────────────────────────────

    def inc(
        self,
        value: float = 1,
        labels: Optional[Mapping[str, str]] = None,
        **kwargs: str,
    ) -> None:
        """Increment a counter by ``value`` (default 1)."""
        if "amount" in kwargs and "amount" not in self.label_keys:
            # Legacy keyword alias (``Counter.inc(amount=3)``) — resolve
            # it BEFORE the monotonicity check so a negative alias
            # cannot slip past the guard.
            value = kwargs.pop("amount")
        if value < 0:
            raise ValueError(
                f"Counter.inc requires a non-negative amount (got {value}); "
                f"use a Gauge for values that can decrease."
            )
        merged = self._merge_labels(labels, kwargs)
        if self.internal:
            self._inc_raw(value, merged)
            return
        folded, invalid_keys = self._fold_labels(merged)
        key = _label_key(folded)
        rejected = False
        with self._lock:
            if key not in self._series:
                if len(self._series) >= _cardinality_cap():
                    rejected = True
                else:
                    self._series[key] = self._empty_series()
            if not rejected:
                self._series[key]["value"] += value
                self._dirty = True
                self._maybe_publish_locked()
            if rejected:
                self._count_cap_rejection()
        if rejected:
            return
        for label_key in invalid_keys:
            self._count_invalid_label(label_key)

    def set(
        self,
        value: float,
        labels: Optional[Mapping[str, str]] = None,
        **kwargs: str,
    ) -> None:
        """Set a gauge to ``value``."""
        merged = self._merge_labels(labels, kwargs)
        if self.internal:
            self._set_raw(value, merged)
            return
        folded, invalid_keys = self._fold_labels(merged)
        key = _label_key(folded)
        rejected = False
        with self._lock:
            if key not in self._series:
                if len(self._series) >= _cardinality_cap():
                    rejected = True
                else:
                    self._series[key] = self._empty_series()
            if not rejected:
                self._series[key]["value"] = value
                self._dirty = True
                self._maybe_publish_locked()
            if rejected:
                self._count_cap_rejection()
        if rejected:
            return
        for label_key in invalid_keys:
            self._count_invalid_label(label_key)

    def observe(
        self,
        value: float,
        labels: Optional[Mapping[str, str]] = None,
        **kwargs: str,
    ) -> None:
        """Record a histogram observation."""
        merged = self._merge_labels(labels, kwargs)
        if self.kind != "histogram":
            # A counter/gauge handle tolerates observe() as a convenience.
            if self.kind == "counter":
                self.inc(value, merged)
            else:
                self.set(value, merged)
            return
        if self.internal:
            with self._lock:
                key = _label_key(merged)
                series = self._series.get(key)
                if series is None:
                    series = self._empty_series()
                    self._series[key] = series
                series["count"] += 1
                series["sum"] += value
                self._record_bucket(series, value)
                self._dirty = True
                self._maybe_publish_locked()
            return
        folded, invalid_keys = self._fold_labels(merged)
        key = _label_key(folded)
        rejected = False
        with self._lock:
            if key not in self._series:
                if len(self._series) >= _cardinality_cap():
                    rejected = True
                else:
                    self._series[key] = self._empty_series()
            if not rejected:
                series = self._series[key]
                series["count"] += 1
                series["sum"] += value
                self._record_bucket(series, value)
                self._dirty = True
            if rejected:
                self._count_cap_rejection()
        if rejected:
            return
        for label_key in invalid_keys:
            self._count_invalid_label(label_key)

    def _record_bucket(self, series: dict[str, Any], value: float) -> None:
        """Store the observation in ONE bucket (non-cumulative)."""
        if not self.buckets:
            return
        index = bisect.bisect_left(self.buckets, value)
        if index < len(self.buckets):
            series["buckets"][index] += 1
        # A value above every bound lives only in the implicit +Inf bucket.

    def _count_cap_rejection(self) -> None:
        """Count a cardinality-cap rejection (called under the metric lock)."""
        metric = _cap_metric
        if metric is None:
            return
        try:
            metric._inc_raw(1, {"metric": self.name})
        except Exception:  # pragma: no cover
            return

    # ── read API (legacy compatibility) ─────────────────────────────────────

    def get(self, labels: Optional[Mapping[str, str]] = None, **kwargs: str) -> float:
        """Current value (sum across series when no labels are given)."""
        merged = self._merge_labels(labels, kwargs) if (labels or kwargs) else {}
        with self._lock:
            if merged:
                series = self._series.get(_label_key(merged))
                if series is None:
                    return 0.0
                if self.kind == "histogram":
                    return float(series["count"])
                if self.kind == "counter":
                    value = series["value"]
                    return int(value) if float(value).is_integer() else float(value)
                return float(series["value"])
            if not self._series:
                return 0 if self.kind == "counter" else 0.0
            if self.kind == "histogram":
                return float(sum(s["count"] for s in self._series.values()))
            total_value = sum(s["value"] for s in self._series.values())
            if self.kind == "counter":
                return int(total_value) if float(total_value).is_integer() else float(total_value)
            return float(total_value)

    def get_count(self, labels: Optional[Mapping[str, str]] = None, **kwargs: str) -> int:
        merged = self._merge_labels(labels, kwargs) if (labels or kwargs) else {}
        with self._lock:
            if merged:
                series = self._series.get(_label_key(merged))
                return 0 if series is None else int(series["count"])
            return int(sum(s["count"] for s in self._series.values()))

    def get_sum(self, labels: Optional[Mapping[str, str]] = None, **kwargs: str) -> float:
        merged = self._merge_labels(labels, kwargs) if (labels or kwargs) else {}
        with self._lock:
            if merged:
                series = self._series.get(_label_key(merged))
                return 0.0 if series is None else float(series["sum"])
            return float(sum(s["sum"] for s in self._series.values()))

    def get_bucket_counts(
        self, labels: Optional[Mapping[str, str]] = None, **kwargs: str
    ) -> tuple[int, ...]:
        """Cumulative per-bucket counts (accumulated from non-cumulative storage)."""
        merged = self._merge_labels(labels, kwargs) if (labels or kwargs) else {}
        with self._lock:
            if merged:
                series = self._series.get(_label_key(merged))
                raw = list(series["buckets"]) if series else [0] * len(self.buckets or ())
            else:
                raw = [0] * len(self.buckets or ())
                for series in self._series.values():
                    for index, count in enumerate(series["buckets"]):
                        raw[index] += count
        cumulative: list[int] = []
        running = 0
        for count in raw:
            running += count
            cumulative.append(running)
        return tuple(cumulative)

    def get_raw_bucket_counts(
        self, labels: Optional[Mapping[str, str]] = None, **kwargs: str
    ) -> tuple[int, ...]:
        """Non-cumulative per-bucket counts (the raw stored state)."""
        merged = self._merge_labels(labels, kwargs) if (labels or kwargs) else {}
        with self._lock:
            if merged:
                series = self._series.get(_label_key(merged))
                return tuple(series["buckets"]) if series else (0,) * len(self.buckets or ())
            raw = [0] * len(self.buckets or ())
            for series in self._series.values():
                for index, count in enumerate(series["buckets"]):
                    raw[index] += count
            return tuple(raw)

    def series_keys(self) -> list[tuple[tuple[str, str], ...]]:
        with self._lock:
            return list(self._series.keys())

    def labels(self, **labels: str) -> "_LabeledHandle":
        """Pre-bound handle (legacy ergonomics)::

            saver_op_latency_seconds.labels(op="aget").observe(0.003)
        """
        return _LabeledHandle(self, dict(labels))

    def reset(self) -> None:
        """Clear all series (test-only)."""
        with self._lock:
            self._series.clear()
            self._dirty = False
            self._published = None
            self._last_publish = 0.0

    # ── publishing ──────────────────────────────────────────────────────────

    def _snapshot(self) -> dict[tuple[tuple[str, str], ...], dict[str, Any]]:
        with self._lock:
            snapshot: dict[tuple[tuple[str, str], ...], dict[str, Any]] = {}
            for key, series in self._series.items():
                copy = dict(series)
                if "buckets" in copy:
                    copy["buckets"] = list(copy["buckets"])
                snapshot[key] = copy
            return snapshot

    def _copy_locked(self) -> dict[tuple[tuple[str, str], ...], dict[str, Any]]:
        """Copy the live series state (caller holds the lock)."""
        snapshot: dict[tuple[tuple[str, str], ...], dict[str, Any]] = {}
        for key, series in self._series.items():
            copy = dict(series)
            if "buckets" in copy:
                copy["buckets"] = list(copy["buckets"])
            snapshot[key] = copy
        return snapshot

    def _publish_locked(self, snapshot: dict[tuple[tuple[str, str], ...], dict[str, Any]]) -> bool:
        """Swap the published pointer (caller holds the lock).

        The O(series) copy is paid at most once per publisher-cadence
        window (R-m5) — never per increment.
        """
        self._published = snapshot
        self._dirty = False
        self._last_publish = time.monotonic()
        return True

    def _maybe_publish_locked(self) -> bool:
        """Re-publish if the cadence window elapsed (caller holds the lock).

        This is the writer-side copy-on-publish: a writer flips the dirty
        flag on every observation (O(1)) and the O(series) copy is paid
        at most once per cadence window, never per increment.
        """
        if self._published is None:
            # First publish — a contended render must have something to serve.
            return self._publish_locked(self._copy_locked())
        if not self._dirty:
            return False
        if (time.monotonic() - self._last_publish) < _publisher_cadence():
            return False
        return self._publish_locked(self._copy_locked())

    def publish(self, force: bool = False) -> bool:
        """Publish the live state as the last-published snapshot.

        Returns True when a snapshot was published.  The publish is
        rate-limited to one per publisher-cadence window unless
        ``force`` is set.
        """
        with self._lock:
            snapshot = self._copy_locked()
            if not force:
                if not self._dirty and self._published is not None:
                    return False
                return self._publish_locked(snapshot)
            self._published = snapshot
            self._dirty = False
            self._last_publish = time.monotonic()
            return True

    def published_snapshot(self) -> Optional[dict[tuple[tuple[str, str], ...], dict[str, Any]]]:
        """The last published snapshot (never None after the first publish)."""
        return self._published


class _LabeledHandle:
    """A thin handle pre-bound to a fixed label combination."""

    __slots__ = ("_metric", "_labels")

    def __init__(self, metric: Metric, labels: dict[str, str]) -> None:
        self._metric = metric
        self._labels = dict(labels)

    def observe(self, value: float) -> None:
        self._metric.observe(value, self._labels)

    def inc(self, value: float = 1) -> None:
        self._metric.inc(value, self._labels)

    def set(self, value: float) -> None:
        self._metric.set(value, self._labels)


# ─── Registration API (the pinned contract) ────────────────────────────────


def register_counter(
    name: str,
    label_keys: Iterable[str] = (),
    allowed_values: Optional[Mapping[str, Iterable[str]]] = None,
    help: Optional[str] = None,
    *,
    family: Optional[str] = None,
    source_idiom: str = "registry",
    durability: str = "process",
    cardinality_weight: int = 1,
    chart_role: Optional[str] = None,
) -> Metric:
    """Register a counter and return its handle."""
    _validate_metric_name(name)
    keys = tuple(label_keys)
    metric = Metric(
        name,
        "counter",
        keys,
        allowed_values,
        help or "",
        None,
        False,
        family=family,
        source_idiom=source_idiom,
        durability=durability,
        cardinality_weight=cardinality_weight,
        chart_role=chart_role,
    )
    return _register(metric)


def register_gauge(
    name: str,
    label_keys: Iterable[str] = (),
    allowed_values: Optional[Mapping[str, Iterable[str]]] = None,
    help: Optional[str] = None,
    *,
    family: Optional[str] = None,
    source_idiom: str = "registry",
    durability: str = "process",
    cardinality_weight: int = 1,
    chart_role: Optional[str] = None,
) -> Metric:
    """Register a gauge and return its handle."""
    _validate_metric_name(name)
    keys = tuple(label_keys)
    metric = Metric(
        name,
        "gauge",
        keys,
        allowed_values,
        help or "",
        None,
        False,
        family=family,
        source_idiom=source_idiom,
        durability=durability,
        cardinality_weight=cardinality_weight,
        chart_role=chart_role,
    )
    return _register(metric)


def register_histogram(
    name: str,
    label_keys: Iterable[str] = (),
    buckets: Optional[Iterable[float]] = None,
    allowed_values: Optional[Mapping[str, Iterable[str]]] = None,
    help: Optional[str] = None,
    *,
    family: Optional[str] = None,
    source_idiom: str = "registry",
    durability: str = "process",
    cardinality_weight: int = 1,
    chart_role: Optional[str] = None,
) -> Metric:
    """Register a histogram and return its handle."""
    _validate_metric_name(name)
    keys = tuple(label_keys)
    bounds = tuple(float(b) for b in buckets) if buckets is not None else DEFAULT_LATENCY_BUCKETS
    ordered = tuple(sorted(set(bounds)))
    for previous, current in zip(ordered, ordered[1:]):
        if current <= previous:
            raise ValueError(
                f"Histogram buckets must be strictly increasing; got {previous} >= {current}."
            )
    metric = Metric(
        name,
        "histogram",
        keys,
        allowed_values,
        help or "",
        ordered,
        False,
        family=family,
        source_idiom=source_idiom,
        durability=durability,
        cardinality_weight=cardinality_weight,
        chart_role=chart_role,
    )
    return _register(metric)


def register_summary(
    name: str,
    label_keys: Iterable[str] = (),
    allowed_values: Optional[Mapping[str, Iterable[str]]] = None,
    help: Optional[str] = None,
    *,
    family: Optional[str] = None,
    source_idiom: str = "registry",
    durability: str = "process",
    cardinality_weight: int = 1,
    chart_role: Optional[str] = None,
) -> Metric:
    """Register a summary-style metric (rendered as a histogram)."""
    _validate_metric_name(name)
    keys = tuple(label_keys)
    metric = Metric(
        name,
        "histogram",
        keys,
        allowed_values,
        help or "",
        DEFAULT_LATENCY_BUCKETS,
        False,
        family=family,
        source_idiom=source_idiom,
        durability=durability,
        cardinality_weight=cardinality_weight,
        chart_role=chart_role,
    )
    return _register(metric)


# ─── Module-level singletons (the FR-5 AC-5.2 surface) ─────────────────────
#
# The legacy names are DEPRECATED ALIASES of these canonical metrics:
# a second exposition of the SAME series, never a second measurement.

#: The canonical counter handle (the canonical metric name is
#: ``ensemble_checkpoint_list_total``).
ensemble_checkpoint_list_total = register_counter(
    "ensemble_checkpoint_list_total",
    help=(
        "Cumulative number of saver.alist(…) invocations observed on the "
        "live message-API path. Expected normal value: 0 (post-PR3 read flip)."
    ),
)
ensemble_checkpoint_list_total.alias_names = ["message_api_checkpoint_list_total"]

#: The F7 checkpoint ``op`` enum — the adjudicated observable set
#: (``VOCABULARY_VERSION`` 2).  ``aget`` is the only OBSERVED producer
#: (``daemon/persistence.py``); ``other`` is the reserved fold target and
#: MUST stay declarable — a disallowed value folds INTO it, so dropping it
#: would push the fold target itself out of the vocabulary.  The legacy
#: ``aput`` / ``adelete`` / ``alist`` values have no producer today
#: (the write path bypasses the saver-op seam and ``alist`` is
#: migration-only), so they are NOT declarable — a value outside the set
#: folds to ``other`` and is counted as an invalid label.
CHECKPOINT_OP_VOCABULARY: frozenset[str] = frozenset({"aget", "other"})

#: The canonical histogram handle (the canonical metric name is
#: ``ensemble_checkpoint_op_seconds``).
ensemble_checkpoint_op_seconds = register_histogram(
    "ensemble_checkpoint_op_seconds",
    label_keys=("op",),
    buckets=CHECKPOINT_OP_BUCKETS,
    allowed_values={"op": CHECKPOINT_OP_VOCABULARY},
    help=(
        "Saver op latency in seconds, labeled by op. Ops: aget (the only "
        "observed saver op) and other (the reserved fold target). "
        "Buckets are Prometheus-style."
    ),
)
ensemble_checkpoint_op_seconds.alias_names = ["message_api_saver_op_latency_seconds"]

# Legacy PYTHON symbol names — the same objects under their historical
# names.  ``daemon/checkpoint_perf.py`` imports these two names and the
# collectors stay wired; the DEPRECATED part is the exposition NAME
# (the alias), not the Python symbol.
checkpoint_list_total = ensemble_checkpoint_list_total
saver_op_latency_seconds = ensemble_checkpoint_op_seconds

# F0.2 — canonical registry family.
_cap_metric = register_counter(
    "ensemble_metrics_cap_rejected_total",
    label_keys=("metric",),
    help=(
        "Observations rejected by the hard cardinality cap, by metric name. "
        "The rejection happens inside the metric's own lock (no TOCTOU)."
    ),
)

# The ``{label}`` value is the LABEL KEY name — always one of the
# observed metric's declared label keys (the observe path raises on an
# unknown key before it can reach here), so the label axis is a closed
# enum of registered label keys, never free text.
_invalid_metric = register_counter(
    "ensemble_metrics_invalid_label_total",
    label_keys=("metric", "label"),
    help=(
        "Label values folded to the reserved 'other' bucket, by metric name "
        "and label key."
    ),
)

_registry_measurements = register_gauge(
    "ensemble_metrics_registry_measurements",
    help=(
        "Number of registered measurement objects in the canonical registry "
        "(NOT the number of series)."
    ),
)

# F0.4 — vocabulary freeze marker.
_vocabulary_version_gauge = register_gauge(
    "ensemble_metrics_vocabulary_version",
    help="Frozen label-vocabulary version of this daemon build.",
)


# ─── Checkpoint READ instrumentation (plan Track-1 item 4, quick-wins) ──────
#
# The read-amplification audit's one adopted fix: instrument the read
# path at the PROXY chokepoint (``daemon/checkpoint_adapter.py`` —
# ``_SaverRetryProxy.aget`` / ``.aget_tuple``) so the "bytes per read"
# and "rows per read" question has a MEASURED answer instead of an
# estimate from a synthetic bench.
#
# WHAT IS MEASURED (and what is NOT):
#   * bytes — the SIZE of the decoded payload the read returned
#     (a bounded deep-size walk, the same estimator the resource-monitor
#     charge seam uses). It is the DECODED size, not the wire size: the
#     serializer's framing overhead is not included.
#   * rows — the number of rows the read RETURNED, derived from the
#     returned structure (1 checkpoint row + one blob row per non-primitive
#     channel value + one row per pending write). It is a DERIVED count,
#     not the server's row counter.
#
# REGISTRY RE-HOMING (metrics-collection WS-B catch-up merge): the
# family now registers THROUGH the canonical registry under
# ``ensemble_checkpoint_*`` names — the registry's frozen ``ensemble_``
# naming rule does not admit the historical ``checkpoint_read_*`` names
# as canonical. The historical names ride as deprecated alias
# expositions (the same one-release alias pattern the FR-5 legacy pair
# uses: a second exposition of the SAME series, never a second
# measurement) and remain the PYTHON symbol names the call sites import.
#
# The size histogram uses log2 buckets from 64 KiB to 8 MiB — the range
# the audit measured the payload amplification in (the "2 MB blob"
# read). Observations outside the range land in the first / ``+Inf``
# bucket.

#: Log2 size buckets (bytes) for the checkpoint read size histogram —
#: 64 KiB → 8 MiB. Prometheus-style upper bounds (cumulative). Every
#: member is an integral power of two — the invariant the bucket-label
#: vocabulary below and ``_format_le`` rely on.
READ_SIZE_BUCKETS: tuple[float, ...] = (
    65536.0, 131072.0, 262144.0, 524288.0,
    1048576.0, 2097152.0, 4194304.0, 8388608.0,
)

#: Frozen bucket-label vocabulary for the bucket-hits counter and the
#: join-by-label surface — derived from ``READ_SIZE_BUCKETS`` plus
#: ``"+Inf"``. All members are integral, so ``str(int(bound))`` equals
#: the unified ``_format_le(bound)`` rendering by construction.
_READ_SIZE_BUCKET_LABELS: frozenset[str] = frozenset(
    {str(int(bound)) for bound in READ_SIZE_BUCKETS} | {"+Inf"}
)

#: Canonical counter (aliased exposition: ``checkpoint_read_ops_total``).
ensemble_checkpoint_read_ops_total = register_counter(
    "ensemble_checkpoint_read_ops_total",
    label_keys=("op",),
    allowed_values={"op": frozenset({"aget", "aget_tuple"})},
    help=(
        "Checkpoint read operations observed at the saver retry proxy, "
        "labeled by op (aget, aget_tuple). One increment per settled read."
    ),
)
ensemble_checkpoint_read_ops_total.alias_names = ["checkpoint_read_ops_total"]

#: Canonical counter (aliased exposition: ``checkpoint_read_rows_total``).
ensemble_checkpoint_read_rows_total = register_counter(
    "ensemble_checkpoint_read_rows_total",
    label_keys=("op",),
    allowed_values={"op": frozenset({"aget", "aget_tuple"})},
    help=(
        "Rows returned by checkpoint reads at the saver retry proxy, "
        "labeled by op. DERIVED count: 1 checkpoint row + one blob row "
        "per non-primitive channel value + one row per pending write."
    ),
)
ensemble_checkpoint_read_rows_total.alias_names = ["checkpoint_read_rows_total"]

#: Canonical counter (aliased exposition: ``checkpoint_read_bytes_total``).
ensemble_checkpoint_read_bytes_total = register_counter(
    "ensemble_checkpoint_read_bytes_total",
    label_keys=("op",),
    allowed_values={"op": frozenset({"aget", "aget_tuple"})},
    help=(
        "Decoded payload bytes returned by checkpoint reads at the saver "
        "retry proxy, labeled by op. Bounded deep-size estimate (the "
        "resource-monitor charge estimator), not the wire size."
    ),
)
ensemble_checkpoint_read_bytes_total.alias_names = ["checkpoint_read_bytes_total"]

#: Canonical counter (aliased exposition:
#: ``checkpoint_read_size_bucket_hits_total``).
ensemble_checkpoint_read_size_bucket_hits_total = register_counter(
    "ensemble_checkpoint_read_size_bucket_hits_total",
    label_keys=("op", "bucket"),
    allowed_values={
        "op": frozenset({"aget", "aget_tuple"}),
        "bucket": _READ_SIZE_BUCKET_LABELS,
    },
    help=(
        "Per-observation bucket attribution for checkpoint read sizes, "
        "labeled by op and bucket (the bucket's upper bound in bytes, or "
        "+Inf). NOT cumulative — one increment per observation, in the "
        "bucket the observation fell into."
    ),
)
ensemble_checkpoint_read_size_bucket_hits_total.alias_names = [
    "checkpoint_read_size_bucket_hits_total"
]

#: Canonical counter (aliased exposition:
#: ``checkpoint_read_measurement_errors_total``). No label keys: the
#: registry renders a no-label counter with no series at its real value
#: (0) — the always-visible tripwire semantics the quick-wins renderer
#: had for this counter carry over unchanged.
ensemble_checkpoint_read_measurement_errors_total = register_counter(
    "ensemble_checkpoint_read_measurement_errors_total",
    help=(
        "Read-instrumentation failures at the saver retry proxy. The "
        "measurement is FAIL-OPEN (a failure never breaks the read), so "
        "this counter is the ONLY signal that the instrumentation itself "
        "stopped working."
    ),
)
ensemble_checkpoint_read_measurement_errors_total.alias_names = [
    "checkpoint_read_measurement_errors_total"
]

#: Leak-signal CONSUMER counter (plan Track-1 item 6). The readiness
#: leak predicate (``GraceTracker._evaluate_leak`` →
#: ``GraceObservation.leak_signal`` → ``/readyz`` ``detail``) has
#: published its verdict for every tick since the grace commission,
#: but nothing alerted on it — the 2026-10-28 idle-in-transaction
#: incident produced leak signals nobody saw. This is the alertable
#: tally: ONE increment per readiness tick the predicate reports
#: ``detected``. Plain (unlabeled) by design: the reason tokens embed
#: tick counts ("(3 ticks)"), so labeling by reason would explode
#: series cardinality; the WARN log line carries the reason detail.
#: Aliased exposition: ``checkpoint_leak_signal_total``.
ensemble_checkpoint_leak_signal_total = register_counter(
    "ensemble_checkpoint_leak_signal_total",
    help=(
        "Leak-signal fires consumed from the readiness leak predicate. "
        "One increment per readiness tick the predicate reports "
        "detected=true. The consumer is FAIL-OPEN: it never affects the "
        "emitter (the grace verdict and the /readyz detail)."
    ),
)
ensemble_checkpoint_leak_signal_total.alias_names = ["checkpoint_leak_signal_total"]

#: Canonical histogram (aliased exposition: ``checkpoint_read_size_bytes``).
ensemble_checkpoint_read_size_bytes = register_histogram(
    "ensemble_checkpoint_read_size_bytes",
    label_keys=("op",),
    buckets=READ_SIZE_BUCKETS,
    allowed_values={"op": frozenset({"aget", "aget_tuple"})},
    help=(
        "Checkpoint read payload size in bytes, labeled by op "
        "(aget, aget_tuple). Log2 buckets from 64 KiB to 8 MiB."
    ),
)
ensemble_checkpoint_read_size_bytes.alias_names = ["checkpoint_read_size_bytes"]

#: Canonical counters (aliased exposition: ``checkpoint_cache_hit_total`` /
#: ``checkpoint_cache_miss_total``) — the read-cache substrate's
#: OBSERVABLE-off contract (read-cache plan §4.4/§4.5). Plain
#: (unlabeled) by design: hit/miss are the only two states, and keeping
#: them label-free avoids touching any frozen label vocabulary
#: (``known_label_keys()`` stays byte-identical — no VOCABULARY_VERSION
#: bump). The counters emit in BOTH switch states: with the cache
#: ENABLED a read increments hit or miss per consultation; with the
#: kill-switch OFF every non-bypass read increments miss (disabled is
#: OBSERVABLE, not silent). Bypass reads (``cache_bypass=True`` — the
#: readiness sentinel) increment NEITHER: they are deliberate
#: non-participants, and counting them as misses would make the
#: hit-rate metric meaningless (the sentinel ticks every 10s).
ensemble_checkpoint_cache_hit_total = register_counter(
    "ensemble_checkpoint_cache_hit_total",
    help=(
        "Checkpoint read-cache HITS served at the saver retry proxy "
        "(post-deserialize CheckpointTuple served from the read cache "
        "without a saver round trip). Increments only while "
        "CHECKPOINT_READ_CACHE_ENABLED is truthy; 0 in the default-OFF "
        "substrate state."
    ),
)
ensemble_checkpoint_cache_hit_total.alias_names = ["checkpoint_cache_hit_total"]

ensemble_checkpoint_cache_miss_total = register_counter(
    "ensemble_checkpoint_cache_miss_total",
    help=(
        "Checkpoint read-cache MISSES at the saver retry proxy. One "
        "increment per non-bypass aget/aget_tuple read that was NOT "
        "served from the read cache — including EVERY read while "
        "CHECKPOINT_READ_CACHE_ENABLED is off (default OFF: all misses, "
        "the observable-off contract). cache_bypass=True reads (the "
        "readiness sentinel) are excluded."
    ),
)
ensemble_checkpoint_cache_miss_total.alias_names = ["checkpoint_cache_miss_total"]

# Legacy PYTHON symbol names — the same objects under their historical
# names. Call sites in ``daemon/checkpoint_perf.py`` (the read
# chokepoint), ``daemon/checkpoint_adapter.py`` (the fail-open
# tripwire) and ``daemon/services/readiness.py`` (the leak consumer)
# import these; the DEPRECATED part is the exposition NAME (the
# alias), not the Python symbol — the same contract the FR-5 legacy
# pair carries.
checkpoint_read_ops_total = ensemble_checkpoint_read_ops_total
checkpoint_read_rows_total = ensemble_checkpoint_read_rows_total
checkpoint_read_bytes_total = ensemble_checkpoint_read_bytes_total
checkpoint_read_size_bucket_hits_total = ensemble_checkpoint_read_size_bucket_hits_total
checkpoint_read_measurement_errors_total = ensemble_checkpoint_read_measurement_errors_total
checkpoint_leak_signal_total = ensemble_checkpoint_leak_signal_total
checkpoint_read_size_bytes = ensemble_checkpoint_read_size_bytes
checkpoint_cache_hit_total = ensemble_checkpoint_cache_hit_total
checkpoint_cache_miss_total = ensemble_checkpoint_cache_miss_total


def read_size_bucket_label(value: float) -> str:
    """The bucket label (``le``-style) a size observation falls into.

    Returns the upper bound of the FIRST bucket that contains the
    value, or ``"+Inf"`` when the value is above the largest bucket.
    The label is the SAME string the histogram renders for its
    ``_bucket`` lines, so the two surfaces can be joined by label.
    """
    for ub in READ_SIZE_BUCKETS:
        if value <= ub:
            return _format_le(ub)
    return "+Inf"


# ─── Test-only reset ────────────────────────────────────────────────────────


def reset_for_tests() -> None:
    """Reset every registered metric. Test-only."""
    with _METRICS_LOCK:
        metrics = list(_METRICS)
    for metric in metrics:
        metric.reset()


# ─── Text exposition (Prometheus classic format) ───────────────────────────

_DEPRECATION_EMITTED: set[str] = set()


def _format_value(value: float) -> str:
    """Render a sample value (integral values stay integral)."""
    if isinstance(value, int):
        return str(value)
    if float(value).is_integer():
        return str(int(value))
    return repr(float(value))


def _format_le(value: float) -> str:
    if value == float("inf"):
        return "+Inf"
    # Prometheus convention: bucket bounds are floats; emit as "1.0", "0.05"
    # not as "1" / "5.0e-2".
    #
    # INTEGRAL bounds render as plain integers ("65536", "1048576") —
    # the byte buckets of the checkpoint-read size histogram would
    # otherwise render in scientific notation ("1.04858e+06"), which is
    # unreadable for an operator and inconsistent with the byte values
    # the metric reports. The latency histograms' integral bounds
    # (1.0 / 5.0 / 10.0) are UNCHANGED by this rule — ``%g`` already
    # rendered them as "1" / "5" / "10", and ``str(int(...))`` is
    # identical for every integral bound, so the registry's frozen
    # bucket-label vocabulary is byte-identical before and after.
    if value.is_integer():
        return str(int(value))
    return f"{value:g}"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _format_line(metric_name: str, labels: Mapping[str, str]) -> str:
    if not labels:
        return metric_name
    parts = ",".join(f'{k}="{_escape(v)}"' for k, v in sorted(labels.items()))
    return f"{metric_name}{{{parts}}}"


def _prom_type(kind: str) -> str:
    return {"counter": "counter", "gauge": "gauge", "histogram": "histogram"}.get(
        kind, "untyped"
    )


def _tier3_allowed(metric: Metric, key: tuple[tuple[str, str], ...]) -> bool:
    """Tier 3 — render-time allowlist predicate (defence in depth)."""
    for label_name, label_value in key:
        if label_name not in metric.label_keys:
            return False
        allowed = metric.allowed_values.get(label_name)
        if allowed is None:
            continue
        if label_value in allowed or label_value == RESERVED_LABEL_VALUE:
            continue
        return False
    return True


def _render_metric(
    name: str,
    metric: Metric,
    snapshot: Optional[dict[tuple[tuple[str, str], ...], dict[str, Any]]],
    contended: bool,
    reason: str = "lock_contended",
) -> list[str]:
    lines: list[str] = []
    if contended:
        lines.append(f"# {name} unavailable: {reason}")
    lines.append(f"# HELP {name} {metric.help}")
    lines.append(f"# TYPE {name} {_prom_type(metric.kind)}")
    data = snapshot or {}
    if metric.kind in ("counter", "gauge"):
        if not data and not metric.label_keys and not contended:
            # A no-label counter with no series still reports its real
            # value (0).  Under contention the value is UNKNOWN — never
            # render a zero for "I have no data" (catalog §0.11).
            lines.append(f"{name} 0")
        for key, series in sorted(data.items()):
            labels = dict(key)
            if not _tier3_allowed(metric, key):
                continue
            lines.append(f"{_format_line(name, labels)} {_format_value(series['value'])}")
    else:  # histogram
        for key, series in sorted(data.items()):
            if not _tier3_allowed(metric, key):
                continue
            labels = dict(key)
            cumulative = 0
            for index, bound in enumerate(metric.buckets or ()):
                cumulative += series["buckets"][index]
                bucket_labels = {**labels, "le": _format_le(bound)}
                lines.append(f"{_format_line(name + '_bucket', bucket_labels)} {cumulative}")
            inf_labels = {**labels, "le": "+Inf"}
            lines.append(f"{_format_line(name + '_bucket', inf_labels)} {series['count']}")
            lines.append(f"{_format_line(name + '_count', labels)} {series['count']}")
            lines.append(
                f"{_format_line(name + '_sum', labels)} {_format_value(series['sum'])}"
            )
    return lines



def _render_frozen_vocabularies() -> list[str]:
    """Render the frozen vocabularies the F0.4 gauge marks.

    Comment lines only (Prometheus text exposition ignores them) — the
    gauge itself is the machine-readable freeze marker.
    """
    tool_categories = sorted(tool_category_vocabulary())
    return [
        "# frozen vocabulary instance_status: "
        + ",".join(sorted(INSTANCE_STATUS_VOCABULARY)),
        "# frozen vocabulary sweep_lane: " + ",".join(SWEEP_LANE_VOCABULARY),
        "# frozen vocabulary mcp_roster: " + ",".join(MCP_ROSTER_VOCABULARY),
        f"# frozen vocabulary tool_category: count={len(tool_categories)} "
        + ",".join(tool_categories),
        f"# frozen vocabulary version: {VOCABULARY_VERSION} ({VERSION_LABEL_POLICY})",
    ]


def render_metrics() -> str:
    """Render the whole registry in Prometheus text-exposition format.

    Never blocks for longer than the per-metric try-acquire budget
    (50 ms).  A family whose lock is contended is served from its last
    published snapshot with a ``# <family> unavailable: lock_contended``
    comment line.
    """
    # Registry bookkeeping gauges (F0.2 / F0.4) are refreshed here.
    with _METRICS_LOCK:
        total = len(_METRICS)
    try:
        _registry_measurements.set(total)
    except Exception:  # pragma: no cover
        pass
    try:
        _vocabulary_version_gauge.set(VOCABULARY_VERSION)
    except Exception:  # pragma: no cover
        pass

    lines: list[str] = []
    with _METRICS_LOCK:
        metrics = list(_METRICS)
    deadline = time.monotonic() + RENDER_TOTAL_BUDGET_SECONDS
    for metric in metrics:
        # Per-family guard (arch §1.5 / plan §6 degradation contract): an
        # exception in ONE family must skip THAT family only — the
        # remaining families still render, and the skipped family is
        # marked with a ``# <family> unavailable: <reason>`` comment
        # (bounded reason code; never a raw traceback).
        try:
            lines.extend(_render_family_lines(metric, deadline))
        except Exception as family_exc:  # noqa: BLE001 — a broken family never breaks the scrape
            lines.append(
                f"# {metric.name} unavailable: render_error:{type(family_exc).__name__}"
            )
            continue
    try:
        lines.extend(_render_frozen_vocabularies())
    except Exception:  # noqa: BLE001 — the footer is informational; never sink the scrape
        pass
    return "\n".join(lines) + ("\n" if lines else "")


def _render_family_lines(metric: Metric, deadline: float) -> list[str]:
    """Render one family (its own lock/copy/render + its aliases).

    Raises on a broken family — :func:`render_metrics` catches and
    degrades per family (arch §1.5 "Render exception in one family").
    """
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        # The render-wide budget is spent — serve the last published
        # snapshot instead of blocking any further.
        return _render_metric(
            metric.name,
            metric,
            metric._published,
            True,
            "render_budget_exhausted",
        )
    acquired = metric._lock.acquire(timeout=min(RENDER_TRY_ACQUIRE_SECONDS, remaining))
    if acquired:
        try:
            # The lock is held, so the live state is a consistent
            # snapshot — render it directly (no staleness).  The
            # copy-on-publish pointer is refreshed here at most once
            # per publisher-cadence window (R-m5) so a contended
            # render can still serve the last published snapshot.
            live = metric._copy_locked()
        finally:
            metric._lock.release()
        snapshot = live
        contended = False
    else:
        snapshot = metric._published
        contended = True
    lines = _render_metric(metric.name, metric, snapshot, contended)
    for alias in metric.alias_names:
        if alias not in _DEPRECATION_EMITTED:
            _DEPRECATION_EMITTED.add(alias)
            logger.warning(
                "Deprecated metric name %s is an alias of %s; migrate to the "
                "canonical name (the alias is removed one release after the "
                "deprecation window).",
                alias,
                metric.name,
            )
        lines.extend(_render_metric(alias, metric, snapshot, False))
    return lines


__all__ = [
    "CHART_ROLES",
    "CHECKPOINT_OP_BUCKETS",
    "CHECKPOINT_OP_VOCABULARY",
    "DURABILITIES",
    "FAMILY_ROLE_CHART",
    "FAMILY_ROLE_STAT",
    "INSTANCE_STATUS_VOCABULARY",
    "MCP_ROSTER",
    "MCP_ROSTER_VOCABULARY",
    "SOURCE_IDIOMS",
    "SWEEP_LANES",
    "SWEEP_LANE_VOCABULARY",
    "VERSION_LABEL_POLICY",
    "DEFAULT_CARDINALITY_CAP",
    "DEFAULT_LATENCY_BUCKETS",
    "DEFAULT_PUBLISHER_CADENCE_SECONDS",
    "LEGACY_ALIAS_NAMES",
    "READ_SIZE_BUCKETS",
    "Metric",
    "RESERVED_LABEL_VALUE",
    "VOCABULARY_VERSION",
    "checkpoint_leak_signal_total",
    "checkpoint_list_total",
    "checkpoint_read_bytes_total",
    "checkpoint_read_measurement_errors_total",
    "checkpoint_read_ops_total",
    "checkpoint_read_size_bucket_hits_total",
    "checkpoint_read_size_bytes",
    "checkpoint_cache_hit_total",
    "checkpoint_cache_miss_total",
    "ensemble_checkpoint_cache_hit_total",
    "ensemble_checkpoint_cache_miss_total",
    "ensemble_checkpoint_leak_signal_total",
    "ensemble_checkpoint_list_total",
    "ensemble_checkpoint_op_seconds",
    "ensemble_checkpoint_read_bytes_total",
    "ensemble_checkpoint_read_measurement_errors_total",
    "ensemble_checkpoint_read_ops_total",
    "ensemble_checkpoint_read_size_bucket_hits_total",
    "ensemble_checkpoint_read_size_bytes",
    "known_label_keys",
    "label_key",
    "publisher_cadence",
    "read_size_bucket_label",
    "register_counter",
    "register_gauge",
    "register_histogram",
    "register_summary",
    "registered_metrics",
    "render_metrics",
    "reset_for_tests",
    "saver_op_latency_seconds",
    "set_cardinality_cap_provider",
    "set_publisher_cadence_provider",
    "tool_category_artifact_path",
    "tool_category_vocabulary",
]
