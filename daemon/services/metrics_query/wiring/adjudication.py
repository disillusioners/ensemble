"""The ADJUDICATION TABLE — every catalog family carries ONE verdict.

The plan's task 4.10 requires: **every catalog family F0.1–F22 has
exactly ONE verdict** (IN / OUT / PARTIAL / ALREADY-LIVE) **with a seam
anchor**, and every OUT metric is **absent from the registry AND from
the ``/metrics`` body**.

This module is the machine-readable SSOT of that table; the pack
(``metrics_family_adjudication_*``) asserts it, and the plan's docs quote
it.

THE VERDICTS
------------
=========  ===========  =================================================
family     verdict       seam / why
=========  ===========  =================================================
F0.1       ALREADY-LIVE  the exposition listener (metrics-collection P0)
F0.2       ALREADY-LIVE  the canonical registry
F0.3       IN            the resource spine (WS-A conditional)
F0.4       ALREADY-LIVE  the vocabulary freeze marker
F1         IN            the loop-lag quantiles
F2         OUT           the VALUE ruling (AM-25 / LR-2) — not the rule
F3         IN            the wedge capture counters
F4         IN            the pool native quantities
F5         IN            the pool derived quantities
F6         IN            the PostgreSQL census
F7         PARTIAL       the bytes histogram only (the write hook is OUT)
F8         PARTIAL       the byte gauges only (the prune counters are OUT)
F9         IN            the readiness family
F10        IN            the job-queue depth
F11        PARTIAL       the pool gauges (the claim latency is OUT)
F12        IN            the sweep counters
F13        PARTIAL       the census gauges (the wake/lifecycle counters are OUT)
F14        OUT           the commission's OUT (new instrumentation)
F15        OUT           the commission's OUT
F16        OUT           the commission's OUT
F17        IN            the MCP health family
F18        PARTIAL       the sessions / tombstones / audit
F19        OUT           no pull-able snapshot
F20        OUT           the commission's OUT
F21        PARTIAL       the three read gauges (the phases are OUT)
F22        OUT           the commission's OUT (an out-of-process writer)
F23        IN            the nest-anomaly family (the anomaly tables)
decision_overlay
           IN            the P1 decision overlay (daemon/services/decision/metrics.py)
F24        IN            the tool-usage family (the phase-1 observation
                         tap's write-time sink; daemon/services/
                         metrics_query/wiring/w5.py)
F25        IN            the host-resource family (16 pull-fed gauges;
                         daemon/services/metrics_query/wiring/w6.py)
F26        IN            the supersession family (five write-time
                         counters, M1–M5; daemon/services/metrics_query/
                         wiring/w7.py; seams daemon/services/
                         supersession.py::emit_*)
=========  ===========  =================================================

**15 full + 6 partial = 21 of 31** — the plan's binding subset.

The ``decision_overlay`` family joined the census on 2026-11-09 (the
Decision Module P1 lane): it is registered through the WIRING registrar
like every other family here, so its label vocabularies carry the
AM-2 enforcement and its metadata carries the AM-3 kwargs.

The ``F24`` family joined the census on 2026-11-21 (the
tool-usage-metrics-p1 lane, Phase 2): registered through the WIRING
registrar like every other family here (the catalog §11 C100 row
carries the correction entry).
"""

from __future__ import annotations

#: family id → (verdict, seam anchor / rationale).
CATALOG_FAMILY_VERDICTS: dict[str, tuple[str, str]] = {
    "F0.1": ("ALREADY-LIVE", "daemon/services/metrics_listener.py (the exposition listener)"),
    "F0.2": ("ALREADY-LIVE", "daemon/checkpoint_metrics.py (the canonical registry)"),
    "F0.3": ("IN", "daemon/services/resource_monitor/flusher.py:161 + sampler.py"),
    "F0.4": ("ALREADY-LIVE", "daemon/checkpoint_metrics.py (the vocabulary marker)"),
    "F1": ("IN", "daemon/services/wedge_capture/lag_probe.py:107-116, :185"),
    "F2": ("OUT", "the VALUE ruling (AM-25 / LR-2) — prod is Darwin-primary"),
    "F3": ("IN", "daemon/services/wedge_capture/triggers.py:202/:237/:281"),
    "F4": ("IN", "daemon/services/readiness.py:658/:685"),
    "F5": ("IN", "daemon/services/wedge_capture/collector.py:19-23"),
    "F6": ("IN", "daemon/services/metrics_census.py (the frozen CensusSnapshot)"),
    "F7": ("PARTIAL", "daemon/persistence.py:632 (the bytes call site only)"),
    "F8": ("PARTIAL", "daemon/services/maintenance.py:531-536 (the byte gauges only)"),
    "F9": ("IN", "daemon/api.py:5015 (the published composite)"),
    "F10": ("IN", "daemon/repositories/job_queue/models.py:40-43"),
    "F11": ("PARTIAL", "daemon/services/worker_pool.py:1518 (no claim latency)"),
    "F12": ("IN", "the sweep services' counters() readers"),
    "F13": ("PARTIAL", "the instances census + the waiting-children query"),
    "F14": ("OUT", "the commission's OUT — a new increment at the usage site"),
    "F15": ("OUT", "the commission's OUT — a new observe at the request sites"),
    "F16": ("OUT", "the commission's OUT — a new counter at the force-abort site"),
    "F17": ("IN", "daemon/mcp/init_guard.py:145-147 (the published snapshot)"),
    "F18": ("PARTIAL", "the gateway service + the durable audit table"),
    "F19": ("OUT", "no pull-able snapshot — a new observe in the compaction hot path"),
    "F20": ("OUT", "the commission's OUT — a new increment at the tap"),
    "F21": ("PARTIAL", "daemon/tools/upgrade_journal.py:159/:165/:255 (the three read gauges)"),
    "F22": ("OUT", "the commission's OUT — an out-of-process textfile writer"),
    "F23": (
        "IN",
        "the anomaly tables (anomaly_reports / anomaly_clusters) + "
        "daemon/services/metrics_query/wiring/w4.py::adapt_f23",
    ),
    # The Decision Module P1 lane's own family (2026-11-09) — the
    # shadow-only overlay's in-process counters, registered through the
    # WIRING registrar (daemon/services/decision/metrics.py).
    "decision_overlay": (
        "IN",
        "daemon/services/decision/metrics.py (the P1 decision overlay's "
        "in-process families)",
    ),
    # The tool-usage-metrics-p1 lane's own family (2026-11-21, Phase 2)
    # — the phase-1 observation tap's aggregate-only write-time counter,
    # registered through the WIRING registrar (wiring/w5.py).
    "F24": (
        "IN",
        "daemon/services/metrics_query/wiring/w5.py::on_tool_usage_event "
        "(the phase-1 observation tap's write-time sink)",
    ),
    # The host-resource-metrics-alerts lane (PART A) — F25, cluster W6:
    # 16 unlabelled gauges over host resources (disk/mem/swap/load/cpu/PSI).
    "F25": (
        "IN",
        "daemon/services/metrics_query/wiring/w6.py::adapt_f25 "
        "(host resources — the daemon data-dir volume)",
    ),
    # The chat-bound-instance-lifecycle lane (P7) — F26, cluster W7: the
    # five WRITE-TIME supersession counters (M1–M5) the supersession act,
    # its three fence gates and the reconcile emit through
    # daemon/services/supersession.py's lazy emit seams. No pull adapter.
    "F26": (
        "IN",
        "daemon/services/metrics_query/wiring/w7.py (M1–M5) — seams "
        "daemon/services/supersession.py::emit_supersession_outcome / "
        "emit_handles_released / emit_refusal / emit_standing_duty_skip / "
        "emit_not_released",
    ),
}

#: The verdicts the table may carry.
VALID_VERDICTS = ("IN", "OUT", "PARTIAL", "ALREADY-LIVE")

#: The families this lane registered (the IN + PARTIAL set).
REGISTERED_FAMILIES: tuple[str, ...] = (
    "F0.3",
    "F1",
    "F3",
    "F4",
    "F5",
    "F6",
    "F7",
    "F8",
    "F9",
    "F10",
    "F11",
    "F12",
    "F13",
    "F17",
    "F18",
    "F21",
    "F23",
    # The Decision Module P1 lane's own family (2026-11-09).
    "decision_overlay",
    # The tool-usage-metrics-p1 lane's own family (2026-11-21, Phase 2).
    "F24",
    # The host-resource-metrics-alerts lane (PART A, 2026-12-10).
    "F25",
    # The chat-bound-instance-lifecycle lane (P7, 2026-12-13) — the five
    # write-time supersession counters.
    "F26",
)

#: The canonical names of every metric that must be ABSENT from the
#: registry and from the ``/metrics`` body.
OUT_METRIC_NAMES: tuple[str, ...] = (
    # F2 — the value ruling.
    "ensemble_thread_cpu_seconds",
    "ensemble_thread_count",
    # F14 / F15 / F16 — the commission's OUT families.
    "ensemble_llm_tokens_total",
    "ensemble_llm_token_usage_missing_total",
    "ensemble_llm_request_total",
    "ensemble_llm_request_seconds",
    "ensemble_llm_stream_stalls_total",
    "ensemble_llm_stream_watchdog_sweep_total",
    # F19 / F20 / F22 — the commission's OUT families.
    "ensemble_compaction_fired_total",
    "ensemble_compaction_occupancy_ratio",
    "ensemble_compaction_precall_estimate_tokens",
    "ensemble_turn_events_total",
    "ensemble_turn_duration_seconds",
    "ensemble_tool_calls_total",
    "ensemble_process_cpu_seconds",
    "ensemble_textfile_last_write_timestamp_seconds",
    # F8 — the OUT half of the PARTIAL family.
    "ensemble_checkpoint_versions_per_thread",
    "ensemble_checkpoint_prune_runs_total",
    # F11 — the OUT half of the PARTIAL family.
    "ensemble_job_claim_latency_seconds",
    # F13 — the OUT half of the PARTIAL family.
    "ensemble_wake_turns_total",
    "ensemble_instance_lifecycle_total",
    # F18 — the OUT half of the PARTIAL family.
    "ensemble_mcps_gateway_session_total",
    # F21 — the OUT half of the PARTIAL family (the phase families).
    "ensemble_journal_op_seconds",
    "ensemble_journal_ops_total",
    "ensemble_upgrade_phase_seconds",
    "ensemble_upgrade_phase_total",
    "ensemble_upgrade_journal_events_total",
)

#: The per-family CLOSED label-space ceiling (the band the plan pins).
#:
#: The values are the catalog's own §1 / D5 label vocabularies
#: MULTIPLIED OUT (a histogram counts its buckets + count + sum per
#: label combination) — the catalog's live ESTIMATE is the subset of
#: combinations that actually fire, so the closed space is the honest
#: upper bound the pack can measure.  The band is a ceiling: the pack
#: asserts the measured closed space never exceeds it.
FAMILY_SERIES_BANDS: dict[str, int] = {
    "F0.3": 8,
    "F1": 9,
    "F3": 6,
    "F4": 14,
    "F5": 4,
    "F6": 15,
    "F7": 20,
    "F8": 4,
    "F9": 53,
    # F10 — 4 admission states + dead_letter + created_total + 5
    # queue-name label values for ensemble_job_queue_oldest_pending_age_seconds.
    "F10": 11,
    "F11": 16,
    "F12": 117,
    "F13": 19,
    "F17": 40,
    "F18": 5,
    "F21": 32,
    # F23 — 13 (reports_total categories) + 39 (13 categories × 3
    # severities, clusters_open) + 13 (rate_limited categories) + 1
    # (the unlabelled AM-13f board-suppression counter) + 1 (the
    # unlabelled C3 capacity-exhausted counter) = 67.
    #
    # AM-2(a) ZERO-HEADROOM: this band equals F23's measured closed
    # space EXACTLY (67 = 67) — ANY vocabulary extension (R1's later
    # lane adds a category ⇒ 13 → 14 ⇒ the closed space grows) REDS
    # the band assertion BY DESIGN.  A vocabulary extension MUST
    # re-declare this band in the SAME change as the vocab.py edit.
    "F23": 67,
    # The Decision Module P1 lane's family (2026-11-09) — the same
    # ZERO-HEADROOM convention as F23: this band equals the measured
    # closed space EXACTLY (411 = 411).  The decision overlay's label
    # vocabularies are BOUNDED (seam_id ∈ the design's four catalog
    # seams, failure_class ∈ 19, reason ∈ 10, mode ∈ 2, verdict ∈ 3,
    # outcome ∈ 3, state ∈ 3), and ANY extension (a new seam id, a new
    # failure class) MUST re-declare this band in the SAME change as
    # the vocabulary edit.
    "decision_overlay": 411,
    # F24 — the tool-usage family (the tool-usage-metrics-p1 lane,
    # Phase 2, 2026-11-21).  Closed space 67 (tool_category) × 2
    # (result) = 134; the band carries **26 explicit headroom** (= 13
    # new categories × 2 results — the vocabulary has grown ~7 times
    # historically).  NEVER zero-headroom: the F23 and decision_overlay
    # bands above are zero-headroom BY DESIGN and must not be copied.
    # The MEASURED closed-space total is 491 + 134 = 625 ≤ 2000 — THE
    # claim (decisions.md D18); the band-sum (Σ bands 846 + 160 + the
    # 89 baseline ≈ 1095) may be cited separately, never as the
    # headline.
    "F24": 160,
    # F25 — the host-resource family (PART A, 2026-12-10): 16 unlabelled
    # gauges (disk 4 + mem 3 + swap 2 + load 3 + cpu 1 + PSI 3) = 16
    # series, unlabelled ⇒ 1 each.
    "F25": 16,
    # F26 — the supersession family (chat-bound-instance-lifecycle P7,
    # 2026-12-13): M1 outcome 5 + M2 handle_kind 17 + M3 surface 11 +
    # M4 reason 1 + M5 (handle_kind 17 × reason 1) 17 = **51 measured**.
    # The band carries deliberate headroom: the M3 refusal-surface
    # vocabulary is the growth axis — a new SITE-fenced entry surface
    # adds one value, and §6.2.1 REQUIRES this band to be re-declared in
    # the SAME change as the vocab growth. Not zero-headroom (F23 and
    # decision_overlay are zero-headroom BY DESIGN and must not be
    # copied).
    "F26": 256,
}

#: The registered baseline (the catalog convention, F7c-inclusive).
BASELINE_SERIES = 89

#: The PLAN'S catalog live-estimate projection — a PLANNING-TIME
#: NUMBER, never a runtime budget (A-6).
#:
#: (a) WHAT IT IS — the plan's post-lane series projection under the
#:     CATALOG convention: the subset of each family's label
#:     combinations that the catalog's live estimate says will
#:     actually fire.  It is authored in the plan set and copied here
#:     so the plan and the code quote ONE figure.
#:
#: (b) IT IS NEVER MACHINE-ENFORCED — no gate, pack or runtime path
#:     compares any measured count against this constant.  It is a
#:     RECORD of the plan's projection, NOT a bound.  The only
#:     enforced bound is the convention-insensitive global cap
#:     (:data:`GLOBAL_SERIES_CAP`), which the adjudication pack
#:     asserts against the MEASURED count.  A band assertion across
#:     the two would be a FALSE RED BY CONSTRUCTION — see (c).
#:
#: (c) THE TWO COUNTING CONVENTIONS DIFFER — the plan's 363 is the
#:     catalog's LIVE ESTIMATE (only the combinations that fire);
#:     the lane's shipped pack MEASURES the CLOSED label space (every
#:     declared combination, with a histogram counting its buckets +
#:     count + sum).  The ceiling convention OVER-COUNTS the dynamic
#:     vocabularies, so the two are NOT comparable — neither family by
#:     family nor in total.  Today the lane MEASURES 336 (closed
#:     space) ⇒ 425 against the 89-series baseline, while the plan
#:     PROJECTS 363 under the other convention.  Neither figure is
#:     "wrong": they answer different questions, and no assertion may
#:     straddle them.
#:
#: (d) THE RENAME (A-6, leader ruling) — the constant used to be named
#:     ``BUDGET_SERIES``, which read like an enforced budget and had
#:     ZERO consumers.  It is renamed so that nothing downstream can
#:     mistake a planning-time projection for a machine-enforced bound.
CATALOG_LIVE_ESTIMATE_SERIES_PROJECTION = 363

#: The global cap (the ≤2000 planning convention).
GLOBAL_SERIES_CAP = 2000


__all__ = [
    "BASELINE_SERIES",
    "CATALOG_LIVE_ESTIMATE_SERIES_PROJECTION",
    "CATALOG_FAMILY_VERDICTS",
    "FAMILY_SERIES_BANDS",
    "GLOBAL_SERIES_CAP",
    "OUT_METRIC_NAMES",
    "REGISTERED_FAMILIES",
    "VALID_VERDICTS",
]
