# HANDOFF — host-resource metric family (F25) + metric-threshold alert engine

HANDOFF_PATH = .agents/shared/planning/sonic-team/host-resource-metrics-alerts/HANDOFF.md
Absolute: /home/nea/ensemble-src-wt-host-metrics-int/.agents/shared/planning/sonic-team/host-resource-metrics-alerts/HANDOFF.md

Feature branch: sonic/host-resource-metrics-alerts
Integration code tip (merge): ae1d5b6f342ae5b6a191e5658b890209f6ef2039
Release tag: v0.32.46 — placed on the HANDOFF tip (the commit carrying this file; its tree == ae1d5b6f3 + this file)
Base: 1aa79f9f435db5f333a7c809b504d511ded2c8df (origin/latest at plan-open, verified un-moved at push time)
Merged diff range: 1aa79f9f4..<tag> — 29 files
Module tips: M1 45211cccf · M2 a97238fa6 · M3 babe38bfe (v0.32.45 cut) → 5c301fea1 (family declaration) + 18c71b0f2 (stamp pair) + 198c4fb74 (! New version 0.32.46)
Complexity verdict: **MEDIUM** (no handover raised)

NOTE ON THE VERSION: v0.32.45 was tagged at the integration tip (802563182) and PUSHED, then the release
stage refused on an INHERITED tree defect (§"Release unblock" below). The release was re-cut as v0.32.46;
v0.32.45 remains in history as a superseded, unstaged tag. Nothing was promoted; live `current` is unchanged.

## Files touched across modules

M1 host-family-f25:
- daemon/services/metrics_query/wiring/w6.py (NEW — 16 gauge registrations, host readers, `adapt_f25`, `HOST_METRIC_NAMES`, `last_readings()`)
- daemon/services/metrics_query/wiring/__init__.py (register_w6_adapters after w5; M3 adds the alert adapter after it)
- daemon/services/metrics_query/wiring/adjudication.py (F25 IN + seam, REGISTERED_FAMILIES, FAMILY_SERIES_BANDS F25=16)
- tests/unit/metrics/test_metrics_family_adjudication.py (re-pins + five alerting paths in both census literals)
- tests/unit/metrics/test_metrics_family_w6.py (NEW — 16 nodes)

M2 alert-engine:
- daemon/services/metrics_query/alerting/__init__.py (NEW — public surface + gating posture)
- daemon/services/metrics_query/alerting/rules.py (NEW — AlertRule, DEFAULT_RULES ×2, typed loud `load_rules`, template validation)
- daemon/services/metrics_query/alerting/engine.py (NEW — OK/FIRING/UNKNOWN state machine, for_s, cooldown, bounded journal)
- daemon/services/metrics_query/alerting/bridge.py (NEW — thread→loop bridge over `emit_lane_anomaly`)
- tests/unit/metrics/test_metric_alert_rules.py / _engine.py / _bridge.py (NEW — 87 nodes total)

M3 integration-alerts:
- daemon/services/metrics_query/alerting/adapter.py (NEW — the LAST stage-A pull adapter)
- daemon/services/metrics_query/wiring/__init__.py (guarded `register_alert_adapter()` after w6)
- daemon/api.py (lifespan: loop capture + anomaly resolver on sampler success; INACTIVE posture log on sampler boot failure; unbind at shutdown)
- tests/unit/metrics/test_metric_alerts_end_to_end.py (NEW — 4 nodes)
- tests/scripts/metric_alerts_live_proof.py (NEW — fresh-interpreter proof harness)
- daemon/__init__.py + pyproject.toml + tests/test_api.py + uv.lock (version bump, separate commits)

Release unblock (M3 follow-up, inherited defect — see Known risks):
- scripts/upgrade/executor_family.sh (declare scripts/maintenance/worktree_retire.py in `executor_family_paths`)
- daemon/tools/upgrade_journal.py (same line in the `EXECUTOR_FAMILY_PATHS` mirror)
- scripts/upgrade/lib.sh + daemon/tools/upgrade_tools.py (stamp pair re-pinned together to 5c301fea1 by `scripts/bump-pipeline-floor.sh`)

Plan: .agents/shared/planning/sonic-team/host-resource-metrics-alerts/plan.md

## What changed

PART A — family **F25** (cluster **W6**), 16 UNLABELLED gauges, `source_idiom="registry"`,
`durability="process"`, `cardinality_weight=1`:
`ensemble_disk_{size,used,avail}_bytes`, `ensemble_disk_used_ratio` (ENCODED: used/size, **never** df
Use%/100), `ensemble_mem_{total,available}_bytes`, `ensemble_mem_used_ratio` (=(total−available)/total),
`ensemble_swap_used_bytes`, `ensemble_swap_used_ratio`, `ensemble_load{1,5,15}`, `ensemble_cpu_count`,
`ensemble_pressure_{cpu,memory,io}_some_avg10`. Readers: `os.statvfs` on the **daemon data-dir volume**
(`ENSEMBLE_DATA_DIR` > `DATA_DIR` > CWD), `ram_guard.platform.memory_info.read_mem_*` (REUSED),
`/proc/meminfo` swap, `/proc/loadavg`, `os.cpu_count()/sched_getaffinity`, `/proc/pressure/*`.
MISSING ≠ ZERO: readers return `float | None`; None ⇒ the series is not set and `last_readings()`
carries None. ONE pull adapter (`adapt_f25`) in sampler stage A — no second sampling loop.

PART B — declarative metric-threshold alerts that feed the EXISTING anomaly system (no chat/notify):
- `AlertRule(rule_id, metric, op, threshold, for_s, severity, category, message, cooldown_s, enabled)`.
- `load_rules(path=None, valid_metric_names=…)`: in-code defaults; `ENSEMBLE_METRIC_ALERTS_FILE` JSON
  **replaces** them; LOUD typed `MetricAlertConfigError` on an unknown metric name, bad op/threshold/
  severity/category, duplicate id, or unknown template placeholder.
- TWO defaults: `disk-used-critical` (used_ratio > 0.95, for_s 300, critical, resource-exhaustion,
  cooldown 3600) and `disk-used-warning` (> 0.90, major, same window/category).
- Engine: OK → FIRING (continuous `for_s`) → RESOLVED (duration_s); **UNKNOWN** on a missing reading
  (journaled once per transition, never OK; UNKNOWN ≥ for_s emits ONE "metric unreadable" anomaly,
  cooldown-bounded; missing while FIRING ⇒ UNKNOWN, never a false RESOLVED). Cooldown gates (re-)FIRING
  and UNKNOWN emissions; RESOLVED always emits and is forced severity **minor**.
- Bounded in-RAM journal: deque(maxlen 256), drop-oldest, lock, `journal_snapshot()`.
- Bridge: sampler thread → `asyncio.run_coroutine_threadsafe` onto the lifespan loop; bounded deque(64)
  + dedupe; loop gone ⇒ log once + drop; every emission exception swallowed. Emission goes through the
  REAL daemon path — `skill_capture_observability.emit_lane_anomaly` + `resolve_anomaly_service`
  (**naming correction: the commission's `report_anomaly_from_daemon` does not exist on latest;
  `emit_lane_anomaly` IS the daemon-side announce**).

PART C — the evaluation adapter is the LAST stage-A pull adapter (reads the values w6 wrote this tick),
the bridge is armed in the `daemon/api.py` lifespan on sampler success, and the boot log states the
posture: **EXPOSITION is gated by `ENSEMBLE_METRICS_ENABLED`; ALERT EVALUATION is gated by the
sampler's boot success alone** — no sampler ⇒ no evaluation ⇒ `[MetricAlerts] INACTIVE` warning.
The engine loads ONCE at first tick (a live rule edit is a restart; no hot-reload).

RELEASE UNBLOCK (inherited defect, disclosed): the release stage refused because
`scripts/maintenance/worktree_retire.py` (landed by the worktree-retirement lane BEFORE this lane's base,
in commits ca967e2e9 / e56ffdef9) was declared in NEITHER `executor_family_paths()` nor the daemon mirror
`EXECUTOR_FAMILY_PATHS` — `scripts/maintenance/` is the STRICT census directory, so NO lane could stage a
release from origin/latest. Fixed with the remedy stage.sh prescribes: declare the path by name in BOTH
lists (non-executable ⇒ NOT added to `executor_family_exec_paths`), then re-pin the provenance PAIR
(`PIPELINE_SCRIPTS_REV` in scripts/upgrade/lib.sh + `PIPELINE_SCRIPTS_FLOOR_COMMIT` in
daemon/tools/upgrade_tools.py) to the same commit 5c301fea1 via the designed single-writer
`scripts/bump-pipeline-floor.sh`. Consequence: the release payload now SHIPS worktree_retire.py (the
directory's "list IS the shipped set" contract) and the daemon-enforced scripts floor advances to 5c301fea1.

## What is UNTESTED

- **A full daemon boot was NOT exercised.** The lifespan wiring (loop capture, resolver, unbind) is
  covered by a SOURCE pin + an import smoke (`import daemon.api` OK), never by a real `create_app` boot.
- **No live daemon / live PG contact.** All anomaly writes were proven against a temp **SQLite**
  AnomalyService via the REAL `accept_report` path; the production PostgreSQL path is not exercised.
- **The real 10 s sampler cadence run over multiple ticks was never observed live** — debounce/cooldown/
  UNKNOWN timing is proven with an injected clock only.
- `resolve_anomaly_service`'s transitive walk through the real manager→job-service chain is NOT unit-
  proven for this lane (the proofs bind a direct service resolver); the walk itself is existing code.
- Bridge done-callback with a future that RAISES is not drilled (emit_lane_anomaly swallows internally).
- Concurrent `evaluate()` from two threads is not tested (the sampler is single-threaded by contract).
- PSI-absent logging is pinned by behavior, not by an exact log string (logged at WARNING).
- A live `/metrics` HTTP scrape carrying F25 was not performed (the fresh-interpreter render is the
  evidence; the door serves the same registry).
- The alert path was not exercised against the anomaly accept path's rate gates under volume.
- **The shipped payload was not promoted** (out of scope — the ceremony lane promotes). The new payload
  member `worktree_retire.py` was not exercised from an INSTALLED tree (only from the checkout, by its
  owner's pack).

## Known risks

- **INHERITED DEFECT FIXED HERE, CROSS-LANE (read before reverting anything):** the executor-family
  declaration + the pipeline-floor move are a FOREIGN lane's release hygiene, fixed in this lane because
  the stage was blocked for every lane. If the worktree-retirement lane lands its own declaration later,
  it will conflict with ours — reconcile to ONE declaration (the path must appear exactly once in both
  lists; `tests/unit/test_executor_family_declarations.py` enforces exactly-one). Anomaly report filed:
  45276aca-5fd4-4675-873a-712144fec51e.
- **The disk metric measures the DAEMON data-dir volume, NOT the PG host's disk.** In an SSH-tunnel /
  remote-PG topology the 95% rule watches the wrong physical disk (same caveat as the maintenance VACUUM
  headroom check). Stated in each metric's HELP + seam.
- **SIBLING-LANE DUPLICATE (must be reconciled):** a sibling lane (job 9e3551f8) was expected to add
  `ensemble_disk_avail_bytes` + `ensemble_disk_used_ratio`. Re-checked at merge time: **no local or
  remote branch carries either name**. If that lane lands later it MUST DROP its duplicate registration —
  `cm._register` has NO duplicate-name guard and duplicates emit duplicate exposition lines.
  No board note was posted (this lane holds no board tool).
- **Alerting is silently absent if the sampler fails to boot** (by design; the boot log says so; nothing
  re-arms it later in the process).
- **Rule changes require a restart** (engine built once). An operator file with a typo disables alerting
  for the process with an ERROR log — it does NOT fall back to defaults (fail-closed).
- **Pre-existing reds are NOT ours and remain:** `tests/unit/metrics/` 10 failed + 1 error at BOTH base
  and tip, node-for-node identical (the daemon-diff confinement pin — 170 base-attributable offenders vs
  LANE_BASE 0b5624dc9; the exposition-identity node — F23 hazard-vocab drift; and 8 host/PG-coupled
  nodes). Net-new red = 0.
- The committed exposition baseline (18 measurements) and its `BASELINE_SHA256` digest are UNTOUCHED:
  the capture runs a fresh interpreter that never imports the wiring package, so a wiring-registered
  family never enters it (VERIFIED at base and at tip). The commission's landmine #4 assumed it would
  move; it does not.
- No FE tab for F25 (`tabs.manifest.ts` union unchanged); discoverable via `GET /api/metrics/families`.
  FOLLOW-UP.
- Optional alert-engine metrics (`ensemble_metric_alerts_firing`, `ensemble_metric_alert_transitions_total`)
  were DECLINED to keep the pinned series arithmetic exact (625 + 16 = 641). FOLLOW-UP.
- `MetricAlertEngine.rules` is read-only: the live-proof harness raises its proof threshold by a
  documented PROOF-only private assignment (`engine._rules`). Runtime rule mutation is not a feature.
- Tag hygiene: **v0.32.45 was tagged and pushed at 802563182, then superseded by the release unblock; it
  is NOT staged.** The release is v0.32.46. Do not promote v0.32.45.

## How to verify

Run on the MERGED tree (any worktree at ae1d5b6f3; `/home/nea/ensemble-src/.venv/bin/python`):

1. The lane's own suites:
   `python -m pytest tests/unit/metrics/test_metrics_family_w6.py tests/unit/metrics/test_metric_alert_rules.py tests/unit/metrics/test_metric_alert_engine.py tests/unit/metrics/test_metric_alert_bridge.py tests/unit/metrics/test_metric_alerts_end_to_end.py -q -p no:randomly`
   → 107 passed, 0 failed.
2. The pinned catalog: `python -m pytest tests/unit/metrics/test_metrics_family_adjudication.py -q -p no:randomly`
   → 47 passed + 1 KNOWN pre-existing red (`test_the_daemon_diff_is_confined_to_the_allowed_files`).
3. Net-new-red check: `python -m pytest tests/unit/metrics/ -q -p no:randomly --tb=no` → 699 passed /
   10 failed / 1 error; the failing-node list must be IDENTICAL to the base list (base at 1aa79f9f4:
   592 passed / 10 failed / 1 error).
4. Live proof (safe; does NOT touch the running daemon):
   `python tests/scripts/metric_alerts_live_proof.py` → 16 real values, FIRING at threshold 0.5,
   RESOLVED at raised threshold 0.99 with duration 10.0, two persisted anomaly rows (major + minor),
   then `LIVE-PROOF: PASS`.
5. Exposition unchanged: `python -c "import sys; sys.path.insert(0,'.'); from tests.helpers.metrics_exposition_baseline import capture_exposition; print([l for l in capture_exposition().splitlines() if l.startswith('ensemble_metrics_registry_measurements')])"`
   → `['ensemble_metrics_registry_measurements 18']`.
6. Registration shape: `python -c "import sys; sys.path.insert(0,'.'); from daemon.services.metrics_query.wiring import registered_families; f=registered_families()['F25']; print(len(f.metrics), f.cluster, f.verdict)"` → `16 W6 IN`.
7. Adapter order: `python -c "import sys; sys.path.insert(0,'.'); from daemon.services.metrics_query.wiring import pull_adapters; print(pull_adapters()[-1].__name__)"` → `adapt_alert_evaluation`.
8. Release mechanics (the unblock): `python -m pytest tests/unit/test_executor_family_declarations.py -q -p no:randomly`
   → 15 passed; `bash tests/test_executor_family_payload.sh` → ALL PASS; `bash tests/test_pipeline_scripts_floor_stamp.sh`
   → PASS=48 FAIL=0; `bash -c 'source scripts/upgrade/executor_family.sh; executor_family_verify_working_tree_census "$PWD"; echo rc=$?'` → rc=0.

## Bash-raises used

none — no bash command exceeded the 600 s default. The three long operations (PyInstaller build, the FE
build, the stage) ran under `proc` (background), never as blocking bash calls.

## Complexity self-assessment

**MEDIUM.** Every seam was pre-verified by the leader and re-verified at plan-open; Part A is a
mechanical registration + reader module; Part B's six acceptance criteria were specified and its two
hard parts each have a house precedent (`FindingJournal`; `emit_lane_anomaly` + `run_coroutine_threadsafe`);
Part C is a thin adapter + lifespan binding. No migration, no live-daemon mutation, no restart, no open
architecture question. Two modules ran in parallel (M1 ∥ M2), one integrated (M3), then one follow-up
(unplanned: the inherited release blocker — mechanical, prescribed by the stage tooling). No raised
handover, no override.
