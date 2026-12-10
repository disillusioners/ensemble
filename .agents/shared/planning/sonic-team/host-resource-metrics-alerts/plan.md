# Plan — host-resource metric family + metric-threshold alert engine

Lane: sonic/host-resource-metrics-alerts
Base: origin/latest @ 1aa79f9f435db5f333a7c809b504d511ded2c8df (verified local == origin)
Version at base: daemon/__init__.py = 0.32.43; tag v0.32.44 exists (ancestor of latest, tagged on a
docs commit whose version file still says 0.32.43 — a sibling-lane inconsistency). Next free tag = v0.32.45.
Complexity verdict: **MEDIUM** (see §7).

## 0. Emperor's ruling (verbatim)

> "in my words before you can see i still concern that we have metrics system but it may not have
> enough metrics, enough feature to support schedule check, improve it if need (disk usage metrics,
> disk usage alert at 95%). go ahead, you can auto decide to improve the system."

## 1. One-call explore (plan-open) — distilled facts that ride into the briefs

- `register_family_metric` (daemon/services/metrics_query/wiring/registry.py:74-89) is the ONLY family
  registration path; it wraps ONE registry (daemon/checkpoint_metrics.py), derives chart_role from the
  chart-primary roster, and has NO duplicate-name guard (cm._register at checkpoint_metrics.py:515 is
  the sibling defect — duplicate names would emit duplicate exposition lines; we must not create one).
- `daemon/services/metrics_query/wiring/__init__.py` IMPORT IS the registration; the sampler imports it
  lazily in its constructor (sampler.py:45-62). Stage A = pull adapters in registration order; a broken
  adapter is logged and the tick CONTINUES (sampler.py:198-209).
- The committed exposition baseline is captured by a FRESH interpreter that imports ONLY
  checkpoint_metrics + metrics_listener.ensure_f0_1_registered → **18 registry measurements, ZERO wiring
  families**. VERIFIED at the lane base (this planning read): capture body = 18 measurements; importing
  the wiring package in the same interpreter → 71 metrics / 18 families. Therefore F25 (registered at
  wiring import) does NOT change the committed baseline artifact or its BASELINE_SHA256 pin. The
  commission's landmine #4 assumption is checked empirically post-merge; if it ever changes, the module
  regenerates deliberately + re-pins the digest.
- The adjudication test (tests/unit/metrics/test_metrics_family_adjudication.py) pins the catalog at 29
  verdicts / 13 IN + 6 PARTIAL / measured total 625; its daemon-diff pin excludes paths under
  `WIRING_ROOT = daemon/services/metrics_query/wiring`, and its both-directions pin requires every
  ALLOWED_DAEMON_DIFF entry to be in LANE_OWNED_DAEMON or PRIOR_ALLOWLIST_ENTRIES.
- PRE-EXISTING RED at the lane base (measured, `pytest tests/unit/metrics/ -q -p no:randomly`): 10 failed
  + 1 error / 592 passed. The daemon-diff pin is one of them (170 offenders vs LANE_BASE 0b5624dc9,
  base-attributable drift); the exposition-identity node is red because F23's hazard vocabulary grew
  (`rdrs_wc_orphan_detector`, `stale_running`) after the artifact was frozen. Our obligation is NET-NEW
  0 against this measured set, not green.
- Memory seams: daemon/services/ram_guard/platform/memory_info.py::read_mem_total_bytes /
  read_mem_available_bytes (/proc/meminfo, injectable PROC_ROOT, never raise) — REUSE.
- disk precedent: daemon/services/maintenance.py:4040-4043 `os.statvfs` (size=f_blocks*f_frsize;
  used=(f_blocks-f_bfree)*f_frsize; avail=f_bavail*f_frsize).
- Anomaly announce precedent: `emit_lane_anomaly` + `resolve_anomaly_service`
  (daemon/services/skill_capture_observability.py:754 / :645). NOTE: the commission's name
  `report_anomaly_from_daemon` does NOT exist on latest — `emit_lane_anomaly` is the real daemon-side
  announce (accept_report caller + late-bound service resolution). This is a correction to carry in HANDOFF.
- Anomaly description is capped at 1000 chars (NestReportConfig.description_max_chars) — keep messages short.
- Bounded journal precedent: daemon/services/resource_anomaly.py:908-978 FindingJournal (deque maxlen +
  byte budget, drop-oldest, lock).
- `Metric.get(labels)` (checkpoint_metrics.py:980) reads the CURRENT in-memory value; a never-set gauge
  returns 0.0. So an alert adapter must NOT use get() to distinguish "missing" from "zero" — the host
  family exposes an explicit last-readings map carrying None for unreadable sources.

## 2. Part A — family F25 (cluster W6), 16 UNLABELLED gauges

Disk (measured path = the install/repo volume root; help + seam name it):
ensemble_disk_size_bytes, ensemble_disk_used_bytes, ensemble_disk_avail_bytes, ensemble_disk_used_ratio.
MEMORY RULE ENCODED: used_ratio = used/size, NEVER df Use%/100 (df rounds up and uses a different
denominator).
Memory: ensemble_mem_total_bytes, ensemble_mem_available_bytes, ensemble_mem_used_ratio
(=(total-available)/total), ensemble_swap_used_bytes, ensemble_swap_used_ratio.
Load/CPU: ensemble_load1, ensemble_load5, ensemble_load15, ensemble_cpu_count.
PSI: ensemble_pressure_cpu_some_avg10, ensemble_pressure_memory_some_avg10, ensemble_pressure_io_some_avg10
(/proc/pressure/*, line "some avg10="; file absent → do not set the series, log once).
No second sampling loop: ONE pull adapter group registered in sampler stage A (w6.py). Readers return
`float | None`; None ⇒ skip `.set()` and record None in `last_readings()`.

## 3. Part B — declarative metric-threshold alerts

Rule: rule_id, metric, op(gt|gte|lt|lte), threshold, for_s, severity(minor|major|critical),
category(anomaly closed vocabulary), message(template), cooldown_s, enabled.
Semantics (frozen in the briefs):
1. for_s debounce — continuous streak; a missing reading breaks it.
2. cooldown_s gates a (re-)FIRING emission: while inside the window the rule does not fire; once the
   window expires and the condition still holds, it fires.
3. Emission = ANOMALY row (no chat/notify).
4. OK→FIRING→RESOLVED journaled with the observed value; RESOLVED carries duration_s, is severity minor,
   and both rows go through the REAL AnomalyService.accept_report path. Bounded in-RAM journal
   (deque maxlen 256, drop-oldest, lock).
5. Missing metric = UNKNOWN (journaled once per transition, never OK, never FIRING); UNKNOWN >= for_s
   emits ONE anomaly (cooldown-bounded) "metric unreadable". Missing while FIRING ⇒ UNKNOWN, no false
   RESOLVED.
6. TWO default rules: disk used_ratio > 0.95 critical / resource-exhaustion / for_s 300 / cooldown 3600
   (message carries {value:.2%} + {avail_gib:.1f}); disk used_ratio > 0.90 major / for_s 300 / cooldown 3600.
Loading: defaults in code; ENSEMBLE_METRIC_ALERTS_FILE JSON REPLACES the defaults; validated LOUDLY
(typed MetricAlertConfigError: unknown metric name, bad op/threshold/severity/category, unknown template
placeholder). Template context: {value},{threshold},{metric},{size_gib},{used_gib},{avail_gib}.
Bridge: thread tick → asyncio.run_coroutine_threadsafe onto the lifespan-captured loop; bounded
queue+dedupe; loop gone ⇒ log once + drop; emission exception never kills the tick.
Optional alert metrics: NOT added (keeps the leader's pin arithmetic 625+16=641 exact); recorded as a
follow-up.

## 4. Part C — integration

Thin evaluation adapter registered LAST in wiring stage A (reads w6.last_readings() written this tick),
lifespan capture of the running loop + anomaly-service resolver in daemon/api.py, boot-log posture
(ENSEMBLE_METRICS_ENABLED governs EXPOSITION only; alert evaluation is governed by the sampler's boot
success — no sampler ⇒ no evaluation, said in the boot log), e2e test, live-proof harness, version bump.

## 5. Module split (disjoint files)

M1 host-family (slot 1): NEW wiring/w6.py; EDIT wiring/__init__.py (register_w6_adapters after w5),
wiring/adjudication.py (F25 IN + seam, REGISTERED_FAMILIES, FAMILY_SERIES_BANDS F25=16),
tests/unit/metrics/test_metrics_family_adjudication.py (29→30, range(1,25)→range(1,26), 13/6→14/6,
625→641, + the five alerting paths in BOTH LANE_OWNED_DAEMON and ALLOWED_DAEMON_DIFF); NEW
tests/unit/metrics/test_metrics_family_w6.py. Verifies the exposition capture stays 18 (no baseline edit).

M2 alert-engine (slot 2): NEW alerting/__init__.py, alerting/rules.py, alerting/engine.py,
alerting/bridge.py; NEW tests/unit/metrics/test_metric_alert_rules.py, test_metric_alert_engine.py,
test_metric_alert_bridge.py. Touches NO file M1 edits.

M3 integration (slot 3, dispatched after M1+M2 merge): NEW alerting/adapter.py; EDIT
wiring/__init__.py (register the alert adapter LAST), daemon/api.py (loop capture + resolver + posture
log); NEW tests/unit/metrics/test_metric_alerts_end_to_end.py, tests/scripts/metric_alerts_live_proof.py;
version bump 0.32.43→0.32.45 in daemon/__init__.py + pyproject.toml + tests/test_api.py + uv.lock
(separate commit "! New version 0.32.45").

## 6. Merge / release

merge --no-ff slots 1,2 (from the same wave) then 3; push origin sonic/host-resource-metrics-alerts:latest
(explicit refspec); tag v0.32.45 at the integration tip; push the tag; stage `scripts/upgrade/stage.sh live`
from an isolated clean worktree detached at the tag (no --allow-stale-stage); claim row carries
release_version + stage_tag; leave the stage tree for the ceremony; Close Gate every other tree.

## 7. Complexity verdict: MEDIUM

Why not HIGH: every seam is pre-verified by the leader and re-verified here; Part A is a mechanical
registration + reader module with an exact idiom; Part B's semantics are fully specified (six acceptance
criteria), and its two hard parts each have a house precedent (FindingJournal; emit_lane_anomaly +
run_coroutine_threadsafe); no migration, no live-daemon mutation, no restart, no open architecture
question. Every module fits one coder turn; two run in parallel and one integrates. Effort is inside the
intake band.

## 8. Risks

- Sibling lane (job 9e3551f8) registers ensemble_disk_avail_bytes + ensemble_disk_used_ratio — duplicate
  names have NO registry guard. Re-check `git ls-remote` + `git log --all` for those names before merge;
  HANDOFF states the sibling must DROP its duplicate registration.
- Pre-existing reds (11 nodes) — report net-new 0, never "green".
- The alert engine is INACTIVE when the sampler fails to boot; stated in the boot log + HANDOFF.
- No FE tab for F25 (discoverable via GET /api/metrics/families) — follow-up.
