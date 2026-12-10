# HANDOFF — host-resource metric family (F25) + metric-threshold alert engine

HANDOFF_PATH = .agents/shared/planning/sonic-team/host-resource-metrics-alerts/HANDOFF.md
Absolute (accepting tree): /home/nea/ensemble-src-wt-host-metrics-int2/.agents/shared/planning/sonic-team/host-resource-metrics-alerts/HANDOFF.md

Feature branch: sonic/host-resource-metrics-alerts-r2
Integration code tip (merge): 6a182f9fb (merge(fix-r2)); this HANDOFF rode the next commit and origin/latest
then MOVED to 3e86b88c0 (sibling docs-only handoff), merged in without conflict (drift merge 12cbc186e). The
release tag v0.32.48 is placed on that final tip; its tree == 6a182f9fb + this file + the sibling's
schedule-metric-conditions/HANDOFF.md.
Base for this revision: origin/latest = 3b50688cc ("! New version 0.32.47"); the original lane tip 12f8ab497
is its ANCESTOR (the sched-metric lanes merged after us and DROPPED their metrics slot — see DECISION below).
File counts (corrected): the ORIGINAL lane diff 1aa79f9f4..12f8ab497 = **26 files**; this revision round's
footprint 3b50688cc..<tip> = **13 files**; the delta vs the previous lane tip 12f8ab497..<tip> = 27 files, of
which 13 are ours and 14 are the sibling's landed sched-metric files that entered through the moved base.
Module tips: M1 45211ccc · M2 a97238fa6 · M3 babe38bfe/5c301fea1/18c71b0f2/198c4fb74 (v0.32.46 lineage) ·
M4 8c7abee0a (revision round 1) + 0ee5e701a (! New version 0.32.48)
Complexity verdict: **MEDIUM** (no handover raised)

## Files touched across modules

M1 host-family-f25 (original round):
- daemon/services/metrics_query/wiring/w6.py (NEW — 16 gauge registrations, host readers, `adapt_f25`, `HOST_METRIC_NAMES`, `last_readings()`)
- daemon/services/metrics_query/wiring/__init__.py (register_w6_adapters after w5; the alert adapter after it)
- daemon/services/metrics_query/wiring/adjudication.py (F25 IN + seam, REGISTERED_FAMILIES, FAMILY_SERIES_BANDS F25=16)
- tests/unit/metrics/test_metrics_family_adjudication.py (re-pins + the five alerting paths in both census literals)
- tests/unit/metrics/test_metrics_family_w6.py (NEW — 16 nodes)

M2 alert-engine (original round):
- daemon/services/metrics_query/alerting/{__init__,rules,engine,bridge}.py (NEW — rule model + typed loud load, OK/FIRING/UNKNOWN state machine with for_s + cooldown + bounded journal, thread→loop bridge over `emit_lane_anomaly`)
- tests/unit/metrics/test_metric_alert_{rules,engine,bridge}.py (NEW — 87 nodes)

M3 integration-alerts (original round):
- daemon/services/metrics_query/alerting/adapter.py (NEW — the LAST stage-A pull adapter)
- daemon/api.py (lifespan loop capture + anomaly resolver + INACTIVE posture log + shutdown unbind)
- tests/unit/metrics/test_metric_alerts_end_to_end.py, tests/scripts/metric_alerts_live_proof.py (NEW)
- daemon/__init__.py + pyproject.toml + tests/test_api.py + uv.lock (version lineage)

Release unblock (original round, inherited defect): scripts/upgrade/executor_family.sh + daemon/tools/upgrade_journal.py
(family declaration), scripts/upgrade/lib.sh + daemon/tools/upgrade_tools.py (stamp pair → 5c301fea1).

M4 revision round 1 (this re-dispatch):
- daemon/services/metrics_query/wiring/w6.py (invalidate `_last_readings` at `adapt_f25` ENTRY)
- daemon/services/metrics_query/alerting/bridge.py (`submit` also refuses a NOT-RUNNING loop)
- tests/unit/metrics/test_metrics_family_w6.py (+2), tests/unit/metrics/test_metric_alert_bridge.py (+1), tests/unit/metrics/test_metric_alerts_end_to_end.py (+1)
- tests/scripts/metric_alerts_live_proof.py (assert exactly 2 rows, severities {major,minor}, both resource-exhaustion)
- test/packs/host_metrics_alert_behaviors.py (NEW — the TESTER's 20-check pack, carried VERBATIM; sha256 3e23b13e…)
- .agents/tester/RESULTS/sonic-host-resource-metrics-alerts-results.md (NEW — carried VERBATIM; sha256 de5676ea…)
- .agents/tester/PACKS.md (+3 lines, the marked `host-metrics-alert-behaviors-sonic-tester-20261210` block, merged after the worktree-retire anchor; no row removed/reordered)
- daemon/__init__.py + pyproject.toml + tests/test_api.py + uv.lock (0.32.48)

Plan: .agents/shared/planning/sonic-team/host-resource-metrics-alerts/plan.md

## What changed

PART A — family **F25** (cluster **W6**), 16 UNLABELLED gauges, `source_idiom="registry"`,
`durability="process"`, `cardinality_weight=1`:
`ensemble_disk_{size,used,avail}_bytes`, `ensemble_disk_used_ratio`, `ensemble_mem_{total,available}_bytes`,
`ensemble_mem_used_ratio`, `ensemble_swap_used_bytes`, `ensemble_swap_used_ratio`, `ensemble_load{1,5,15}`,
`ensemble_cpu_count`, `ensemble_pressure_{cpu,memory,io}_some_avg10`. Readers: `os.statvfs` on the **daemon
data-dir volume** (`ENSEMBLE_DATA_DIR` > `DATA_DIR` > CWD), `ram_guard.platform.memory_info.read_mem_*`
(REUSED), `/proc/meminfo` swap, `/proc/loadavg`, `os.cpu_count()/sched_getaffinity`, `/proc/pressure/*`.
MISSING ≠ ZERO: readers return `float | None`; None ⇒ the series is not set and `last_readings()` carries
None. ONE pull adapter (`adapt_f25`) in sampler stage A — no second sampling loop.

PART B — declarative metric-threshold alerts feeding the EXISTING anomaly system (no chat/notify):
- `AlertRule(rule_id, metric, op, threshold, for_s, severity, category, message, cooldown_s, enabled)`;
  `load_rules(path=None, valid_metric_names=…)` with in-code defaults and `ENSEMBLE_METRIC_ALERTS_FILE` JSON
  **replacing** them; LOUD typed `MetricAlertConfigError` (unknown metric/op/severity/category/duplicate id/
  unknown placeholder).
- TWO defaults: `disk-used-critical` (used_ratio > 0.95, for_s 300, critical, resource-exhaustion, cooldown
  3600) and `disk-used-warning` (> 0.90, major, same window/category).
- Engine: OK → FIRING (continuous `for_s`) → RESOLVED (duration_s); explicit **UNKNOWN** on a missing reading
  (journaled once per transition; UNKNOWN ≥ for_s emits ONE "metric unreadable" anomaly, cooldown-bounded;
  missing while FIRING ⇒ UNKNOWN, never a false RESOLVED). Cooldown gates (re-)FIRING and UNKNOWN emissions;
  RESOLVED always emits and is forced severity **minor**. Bounded in-RAM journal (deque 256, drop-oldest, lock).
- Bridge: sampler thread → `asyncio.run_coroutine_threadsafe`; bounded deque(64) + dedupe; loop absent/closed/
  **not-running** ⇒ log once + drop; every emission exception swallowed. Emission goes through the REAL daemon
  path — `skill_capture_observability.emit_lane_anomaly` + `resolve_anomaly_service` (the commission's
  `report_anomaly_from_daemon` does not exist on latest; `emit_lane_anomaly` IS the daemon-side announce).

PART C — the evaluation adapter is the LAST stage-A pull adapter (reads the values w6 wrote THIS tick), the
bridge is armed in the `daemon/api.py` lifespan on sampler success, and the boot log states the posture:
**EXPOSITION is gated by `ENSEMBLE_METRICS_ENABLED`; ALERT EVALUATION is gated by the sampler's boot success
alone** — no sampler ⇒ no evaluation ⇒ `[MetricAlerts] INACTIVE`. Engine loads ONCE at first tick.

REVISION ROUND 1 (this re-dispatch, reviewer minors): (a) `adapt_f25` invalidates `_last_readings` at ENTRY,
so a mid-body raise leaves all-None readings and the alert adapter evaluates UNKNOWN instead of the previous
tick's values (regression tests added at both producer and consumer); (b) `submit()` now treats a NOT-RUNNING
loop as gone (no coroutine queued into a closing loop, no RuntimeWarning; the test loop helpers gained a
`call_soon_threadsafe` started-handshake so handoff tests genuinely run); (c) the live-proof harness now
ASSERTS exactly 2 persisted anomaly rows (severities {major, minor}, both resource-exhaustion) instead of
printing them.

RELEASE UNBLOCK (inherited defect, original round, disclosed): `scripts/maintenance/worktree_retire.py` was
undeclared in `executor_family_paths` + `EXECUTOR_FAMILY_PATHS` (STRICT census), making origin/latest
unstageable for every lane; fixed by declaring it by name in both lists (not the exec list — mode 644) and
re-pinning `PIPELINE_SCRIPTS_REV`/`PIPELINE_SCRIPTS_FLOOR_COMMIT` to 5c301fea1 via `scripts/bump-pipeline-floor.sh`.

## What is UNTESTED

- **A full daemon boot was NOT exercised.** Lifespan wiring (loop capture, resolver, unbind) is covered by a
  SOURCE pin + an import smoke, never by a real `create_app` boot.
- **No live daemon / live PG contact.** Anomaly writes proven against a temp **SQLite** AnomalyService via the
  REAL `accept_report`; the production PostgreSQL path is not exercised.
- **The real 10 s sampler cadence over live ticks was never observed** — debounce/cooldown/UNKNOWN timing is
  proven with an injected clock only.
- `resolve_anomaly_service`'s transitive walk through the real manager→job-service chain is NOT unit-proven
  (the proofs bind a direct service resolver); the walk itself is existing code.
- Bridge done-callback with a future that RAISES is not drilled (emit_lane_anomaly swallows internally).
- Concurrent `evaluate()` from two threads is not tested (the sampler is single-threaded by contract).
- PSI-absent logging is pinned by behavior, not by an exact log string.
- A live `/metrics` HTTP scrape carrying F25 was not performed (the fresh-interpreter render is the evidence).
- The alert path was not exercised against the anomaly accept path's rate gates under volume.
- **The staged binary was not executed**; the payload was not promoted (the ceremony lane promotes).
- `worktree_retire.py` was not exercised from an INSTALLED tree (only from the checkout, by its owner's pack).

## Known risks

- **COLLISION — RESOLVED (verified at this base, replacing the earlier FALSE claim).** Branch
  `sonic/sched-metric-metrics` @ `1eb0a848e` ("feat(metrics): F25 disk/volume family in wiring/w6.py (W7
  cluster)"; live worktree `/home/nea/ensemble-src-wt-sched-metric-metrics`) claimed the SAME file slot
  `daemon/services/metrics_query/wiring/w6.py`, the SAME family id F25, cluster **W7**, with FOUR overlapping
  names (`ensemble_disk_{size,used,avail}_bytes`, `ensemble_disk_used_ratio`) and a DIFFERENT `used`
  definition — theirs `used = size - avail` (`f_bavail`, **includes** root-reserved blocks) at :278. At merge
  the sibling DROPPED its metrics slot (commits 77d834a5b / bb6b108e4 "metrics slot dropped — F25
  host-resource family landed in parallel"; 8174ed4db "reattribute F25 disk metrics to host-resource
  family"). origin/latest carries exactly ONE F25 family (W6, all 16 names exactly once — re-verified) and the
  LANDED arithmetic is authoritative. **The dead branch `1eb0a848e` must NOT be revived. Any future disk
  metric EXTENDS the landed `w6.py` and NEVER re-creates the slot; a second definition of `used_ratio` is
  FORBIDDEN.** (The earlier HANDOFF line "no local or remote branch carries either name" was FALSE — that
  check only scanned `refs/remotes/origin` and missed the local branch; corrected here.)
- **DECISION — disk "used" arithmetic (named ruling):** `used = (f_blocks - f_bfree) * f_frsize` — it
  EXCLUDES root-reserved blocks, matches `df`'s Used column, and is the only definition used by
  `ensemble_disk_used_ratio = used/size`. It is NEVER `Use%/100` (df's Use% is a rounded-up CEILING over a
  different denominator — at 0.8 true it reports 0.8889). `avail` remains `f_bavail * f_frsize` (what a
  non-root writer may allocate). One producer, one definition, one ratio.
- **INHERITED DEFECT FIXED (cross-lane):** the executor-family declaration + the pipeline-floor move
  (5c301fea1) are a FOREIGN lane's release hygiene, fixed because the stage was blocked for every lane. If the
  worktree-retirement lane lands its own declaration later, reconcile to ONE declaration (exactly-one enforced
  by tests/unit/test_executor_family_declarations.py). Anomaly reports: 45276aca (census) and a43a14a9
  (reviewer-filed).
- **The disk metric measures the DAEMON data-dir volume, NOT the PG host's disk** (SSH-tunnel/remote-PG
  topology watches the wrong physical disk — same caveat as the maintenance VACUUM headroom check).
- **Alerting is silently absent if the sampler fails to boot** (by design; the boot log says so; no re-arm).
- **Rule changes require a restart** (engine built once). A typo'd operator file disables alerting for the
  process with an ERROR log — never a silent fallback to defaults.
- **Pre-existing reds remain** (measured pristine at this base): `tests/unit/metrics/` 10 failed + 1 error,
  node-for-node identical at base and tip (daemon-diff pin — base-attributable 170 offenders vs LANE_BASE
  0b5624dc9; exposition-identity — F23 hazard-vocab drift; 8 host/PG-coupled nodes). Net-new red = 0.
- The committed exposition baseline (18 measurements) and its `BASELINE_SHA256` digest are UNTOUCHED — the
  fresh capture never imports the wiring package, so a wiring-registered family cannot enter it.
- No FE tab for F25 (`tabs.manifest.ts` union unchanged); discoverable via `GET /api/metrics/families`.
- Optional alert-engine metrics were DECLINED (they would move the pinned 625+16=641 arithmetic). FOLLOW-UP.
- `MetricAlertEngine.rules` is read-only; the live-proof harness raises its proof threshold via a documented
  PROOF-only private assignment. Runtime rule mutation is not a feature.
- Tag hygiene: v0.32.45 (802563182) and v0.32.46 (12f8ab497) are SUPERSEDED and unstaged lineage tags; the
  release of record is **v0.32.48**. Do not promote the older two.

## How to verify

Run on the MERGED tree (any worktree at the code tip 6a182f9fb; `/home/nea/ensemble-src/.venv/bin/python`):

1. The lane's own suites:
   `python -m pytest tests/unit/metrics/test_metrics_family_w6.py tests/unit/metrics/test_metric_alert_rules.py tests/unit/metrics/test_metric_alert_engine.py tests/unit/metrics/test_metric_alert_bridge.py tests/unit/metrics/test_metric_alerts_end_to_end.py -q -p no:randomly`
   → 111 passed (107 + 4 revision regressions).
2. The registered tester pack (gate-verifiable): `python test/packs/host_metrics_alert_behaviors.py`
   → `SUMMARY: 20/20 checks passed` / `ALL-BEHAVIORS: PASS`.
3. The pinned catalog: `python -m pytest tests/unit/metrics/test_metrics_family_adjudication.py -q -p no:randomly`
   → 47 passed + 1 KNOWN pre-existing red (`test_the_daemon_diff_is_confined_to_the_allowed_files`).
4. Net-new-red check: `python -m pytest tests/unit/metrics/ -q -p no:randomly --tb=no` → 703 passed /
   10 failed / 1 error; the failing-node list must be IDENTICAL to the pristine-base list.
5. Live proof (safe; does NOT touch the running daemon): `python tests/scripts/metric_alerts_live_proof.py`
   → 16 real values, FIRING at threshold 0.5, RESOLVED at raised 0.99 with duration 10.0, **asserted** 2
   persisted rows (major + minor, resource-exhaustion), `LIVE-PROOF: PASS`.
6. Exposition unchanged, registration shape, adapter order:
   `capture_exposition()` → 18 measurements; `registered_families()['F25']` → 16 / W6 / IN;
   `pull_adapters()[-1].__name__` → `adapt_alert_evaluation`.
7. Release mechanics: `python -m pytest tests/unit/test_executor_family_declarations.py -q -p no:randomly` → 15;
   `bash tests/test_executor_family_payload.sh` → ALL PASS; `bash tests/test_pipeline_scripts_floor_stamp.sh`
   → PASS=48 FAIL=0; census rc=0.

## Bash-raises used

none — no bash command exceeded the 600 s default; the PyInstaller build, the FE build and the stage ran
under `proc` (background), never as blocking bash calls.

## Complexity self-assessment

**MEDIUM.** Every seam was pre-verified by the leader and re-verified at plan-open; Part A is a mechanical
registration + reader module; Part B's six acceptance criteria were specified and each hard part has a house
precedent (`FindingJournal`; `emit_lane_anomaly` + `run_coroutine_threadsafe`); Part C is a thin adapter +
lifespan binding. Two modules ran in parallel (M1 ∥ M2), one integrated (M3), then one inherited-blocker
follow-up (mechanical, prescribed) and one review-driven revision round (three surgical minors + a pack carry).
No raised handover, no override.
