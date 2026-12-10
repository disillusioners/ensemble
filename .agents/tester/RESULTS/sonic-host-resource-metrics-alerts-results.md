TEST: PASS

# Sonic integration wave `host-resource-metrics-alerts` (v0.32.46)

- **Tester**: sonic-tester (fresh, independent re-run; no report relayed)
- **Tip under test**: `12f8ab4973fda3a914b21f349a645877dcd2485a` (== peeled `v0.32.46`)
- **Base**: `1aa79f9f435db5f333a7c809b504d511ded2c8df`
- **Merged diff**: `1aa79f9f4..12f8ab497` — 26 files, +4812/−11 (14 commits incl. merge + version bump)
- **Worktrees (mine, detached)**: `/home/nea/ensemble-src-wt-tst-host-metrics` (tip), `/home/nea/ensemble-src-wt-tst-host-metrics-base` (base), `/home/nea/ensemble-src-wt-tst-host-metrics-mut` (throwaway mutants, reverted byte-identically and removed)
- **Interpreter**: `/home/nea/ensemble-src/.venv/bin/python` (Python 3.13.15, pytest 9.0.2), CWD = worktree root; `import daemon` verified to resolve inside the tree under test.
- **Verdict**: **TEST: PASS** — every required behavior demonstrated by an executed run; 3/3 mutants RED; positive control GREEN; net-new regression red 0; live proof PASS; release tag peel exact.

## 1. Packs run

| Pack / leg | Command | Result |
|---|---|---|
| Lane suites (5 files) | `pytest tests/unit/metrics/test_metrics_family_w6.py test_metric_alert_engine.py test_metric_alert_rules.py test_metric_alert_bridge.py test_metric_alerts_end_to_end.py -q -p no:randomly -p no:cacheprovider` | **107 passed** in 2.00 s |
| `host_metrics_alert_behaviors` (NEW pack, registered) | `timeout 300 python test/packs/host_metrics_alert_behaviors.py` | **20/20 checks PASS**, rc=0 |
| Whole `tests/unit/metrics/` @ TIP | `pytest tests/unit/metrics/ -q -p no:randomly -p no:cacheprovider --tb=no -rfEs` | **699 passed / 10 failed / 1 error** in 41.91 s |
| Whole `tests/unit/metrics/` @ BASE | same flags | **592 passed / 10 failed / 1 error** in 40.36 s |
| Version pin | `pytest tests/test_api.py::test_health_check -q` | **1 passed** (`data["version"] == "0.32.46"`) |
| Adjudication file alone | `pytest tests/unit/metrics/test_metrics_family_adjudication.py -q -rf` | **47 passed / 1 failed** (the known pre-existing red) |
| Release-mechanics seam (cross-lane unblock) | see §6 | all GREEN on TIP; census RED on BASE (defect reproduced) |

## 2. Required behaviors A–G (all demonstrated by executed runs)

Harness: `test/packs/host_metrics_alert_behaviors.py` (also `/tmp/tst-host-metrics/behavior_harness.py` during the wave). Command for every row: `cd /home/nea/ensemble-src-wt-tst-host-metrics && timeout 300 /home/nea/ensemble-src/.venv/bin/python test/packs/host_metrics_alert_behaviors.py [a..g]`.

| # | Behavior | Verdict | Decisive output line |
|---|---|---|---|
| A | for_s debounce: `< for_s` never fires; `= for_s` fires; missing breaks streak | **PASS** | `A.short-streak-no-fire: PASS t0=[] t299=[]` · `A.reaching-for_s-fires: PASS emission=firing state=FIRING` · `A.missing-breaks-streak: PASS journal_kinds=['unknown', 'unknown_recovered', 'firing'] t450=0 t451=1` |
| B | cooldown: re-fire inside `cooldown_s` suppressed; fires after expiry | **PASS** | `B.refire-inside-cooldown-suppressed: PASS f2=[] journal_delta=0` · `B.refire-after-cooldown-fires: PASS f3=firing state=FIRING` |
| C | missing metric ⇒ UNKNOWN, never OK; never a false RESOLVED | **PASS** | `C.missing-state-unknown: PASS state=UNKNOWN journal=['unknown']` · `C.unreadable-anomaly-at-for_s: PASS e300=[('unknown', 'metric unreadable: m published no reading for 300s (>= for_s 300s)')]` · `C.missing-while-firing-no-false-resolved: PASS state=UNKNOWN journal=['firing', 'unknown'] emissions=['unknown']` |
| D | RESOLVED records `duration_s`; value at each transition recorded | **PASS** | `D.resolved-duration-and-values: PASS firing(value=0.99,at=0.0) resolved(value=0.5,at=10.0,duration_s=10.0) journal_values=[0.99, 0.5]` |
| E | typo'd metric name surfaces LOUDLY at load (typed error naming rule/field) | **PASS** | `E.typo-metric-loud-load: PASS MetricAlertConfigError: rule 'disk-typo': field 'metric': unknown metric name 'ensemble_disk_used_ration' (not in valid_metric_names)` (explicit path AND `ENSEMBLE_METRIC_ALERTS_FILE` route) |
| F | `used_ratio == used/size` and `!= df Use%/100` (fake statvfs, `f_bavail < f_bfree`) | **PASS** | `F.ratio-equals-used-over-size: PASS reader=0.8 adapter=0.8 used=3276800.0 size=4096000.0 avail=409600.0 expected=0.8` · `F.ratio-differs-from-df-use-pct: PASS used_ratio=0.8 vs df_use%=0.888889 (diff=0.088889)` |
| G | default rules: critical 0.95 / warning 0.90, resource-exhaustion, for_s 300, cooldown 3600 | **PASS** | `G.default-rules-present: PASS count=2 crit=...threshold=0.95, for_s=300.0, severity='critical', category='resource-exhaustion'...cooldown_s=3600.0 warn=...threshold=0.9, severity='major'...` · `G.defaults-load-validated: PASS loaded=('disk-used-critical', 'disk-used-warning')` |

Note on C: the `for_s=0` test rule legitimately emits the one "metric unreadable" anomaly on the same tick (documented same-tick-counts convention, mirroring `_maybe_fire`); the requirement actually tested is *no false RESOLVED*, which holds.

## 3. Sensitivity — mutants that MUST fail (each on the throwaway worktree, then reverted byte-identically)

| Mutant | Diff (essence) | Command | Red output |
|---|---|---|---|
| (i) ratio → df Use%/100 | `w6.py`: `return used / size` → `return used / (used + avail)` in `read_disk_used_ratio`, and `disk_ratio = disk_used / disk_size` → `disk_used / (disk_used + disk_avail)` in `adapt_f25` | `python apply_mutant.py ratio && python behavior_harness.py <mut> f` | `BEHAVOR F.ratio-equals-used-over-size: FAIL reader=0.8888888888888888 adapter=0.8888888888888888 ... expected=0.8` · `F.ratio-differs-from-df-use-pct: FAIL ... diff=0.000000` — **0/2** |
| (ii) debounce deleted | `engine.py` `_maybe_fire`: `if held < rule.for_s:` → `if False:` | `python apply_mutant.py debounce && python behavior_harness.py <mut> a` | `A.short-streak-no-fire: FAIL t0=[AlertTransition(... kind='firing', value=0.99, at=0.0 ...)]` · `A.reaching-for_s-fires: FAIL` · `A.missing-breaks-streak: FAIL` — **0/3** |
| (iii) UNKNOWN broken (missing → OK) | `engine.py` `_tick_missing`: `state.phase = STATE_UNKNOWN` → `STATE_OK` | `python apply_mutant.py unknown && python behavior_harness.py <mut> c` | `C.missing-state-unknown: FAIL state=OK journal=['unknown', 'unknown', 'unknown']` · `C.unreadable-anomaly-at-for_s: FAIL e300=[]` · `C.non-numeric-is-unknown: FAIL` · `C.missing-while-firing-no-false-resolved: FAIL` — **2/6** |

Revert proof after every leg: `git status --short` EMPTY + `git diff --stat` EMPTY in the mutant worktree; the pack's own `apply_mutant.py` refuses to patch unless the expected text occurs exactly once.

**Positive control (harness not vacuous):** the identical harness on the unmutated tree — tip worktree **20/20 PASS** AND the reverted mutant worktree **20/20 PASS** (`SUMMARY: 20/20 checks passed / ALL-BEHAVIORS: PASS`).

## 4. Regression comparison — TIP vs BASE failing-node sets

Command both legs: `pytest tests/unit/metrics/ -q -p no:randomly -p no:cacheprovider --tb=no -rfEs`, then `grep -E '^(FAILED|ERROR) ' | sort -u`.

- TIP: `10 failed, 699 passed, 1 error in 41.91s`
- BASE: `10 failed, 592 passed, 1 error in 40.36s`
- **Failing-node sets: 11 nodes each, `diff` EMPTY — byte-identical (full lines including order-independent sort). Net-new red = 0.** The dev claim (699P/10F/1E vs 592P/10F/1E, identical set) is **verified**.

Exact node ids (identical on both legs):
```
FAILED tests/unit/metrics/test_metrics_family_adjudication.py::TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files
FAILED tests/unit/metrics/test_metrics_family_w3.py::TestF21Journal::test_the_conditionality_evidence_is_recorded_in_the_plan
FAILED tests/unit/metrics/test_metrics_family_w4.py::TestThePublishLeg::test_a_seeded_row_publishes_a_live_series_on_the_provider
FAILED tests/unit/metrics/test_metrics_query_auth_matrix.py::TestAuthOnMatrix::test_the_real_app_401s_an_unauthenticated_caller[/api/metrics/families]
FAILED tests/unit/metrics/test_metrics_query_auth_matrix.py::TestAuthOnMatrix::test_the_real_app_401s_an_unauthenticated_caller[/api/metrics/snapshot]
FAILED tests/unit/metrics/test_metrics_query_auth_matrix.py::TestAuthOnMatrix::test_the_real_app_401s_an_unauthenticated_caller[/api/metrics/series]
FAILED tests/unit/metrics/test_metrics_query_routes.py::TestExpositionStructuralIdentity::test_the_exposition_body_matches_the_masked_base_artifact
FAILED tests/unit/metrics/test_metrics_query_scope_cage.py::TestThreeWayCage::test_the_mount_census_reads_40
FAILED tests/unit/metrics/test_metrics_query_scope_cage.py::TestThreeWayCage::test_the_class_manifest_family_count_reads_36
FAILED tests/unit/metrics/test_metrics_query_scope_cage.py::TestThreeWayCage::test_the_three_way_form_holds_together
ERROR tests/unit/metrics/test_metrics_query_scope_cage.py::TestThreeWayCage::test_the_declared_route_census_reads_120
```
Attribution (executed, not assumed): base-identical on both legs; failure classes are base-attributed census drift (`include_router` census 43 vs pinned 40 — other lanes' routes), env-coupled `AuthConfig` issuer mismatch (`https://door.ensem.dev` vs `https://idp.test`), and PG-coupled (`PG_TEST_PASSWORD is not set`). The adjudication node is additionally documented in `.agents/tester/QUARANTINE.md`; the other 10 are not individually listed there — their pre-existing status rests on this executed base run.

## 5. Version pin

`tests/test_api.py::test_health_check` asserts `data["version"] == "0.32.46"`; `daemon/__init__.py` = `0.32.46` at tip (base was `0.32.43`). **1 passed.**

## 6. Release-mechanics seam (the cross-lane inherited defect — in the merged diff)

| Check | TIP | BASE |
|---|---|---|
| `pytest tests/unit/test_executor_family_declarations.py` | **15 passed** | 15 passed (this unit test does NOT catch the missing declaration — enforcement is the census) |
| `executor_family_verify_working_tree_census "$PWD"` | **rc=0** | **rc=1**, output names `scripts/maintenance/worktree_retire.py` (the inherited defect reproduced) |
| `bash tests/test_executor_family_payload.sh` | **130 passed, 0 failed — ALL PASS** | n/a |
| `bash tests/test_pipeline_scripts_floor_stamp.sh` | **PASS=48 FAIL=0**; `floor=5c301fea1…` `stamp=5c301fea1…` `head=12f8ab497` | n/a |
| Stamp-pair identity | `lib.sh PIPELINE_SCRIPTS_REV` == `upgrade_tools.py PIPELINE_SCRIPTS_FLOOR_COMMIT` == `5c301fea15953b6cc3535499c77887f8eade3dde`; floor is an ancestor of the tip | — |
| Exposition baseline | `['ensemble_metrics_registry_measurements 18']` | `['ensemble_metrics_registry_measurements 18']` (untouched) |
| F25 registration | `16 W6 IN` | n/a |
| Adapter order | `pull_adapters()[-1].__name__ == 'adapt_alert_evaluation'` | n/a |

## 7. Live proof (independent re-run, fresh interpreter, TIP)

Command: `cd /home/nea/ensemble-src-wt-tst-host-metrics && TMPDIR=/tmp/tst-host-metrics/liveproof-tmp PYTHONDONTWRITEBYTECODE=1 timeout 300 strace -f -e trace=openat,open,creat,mkdir,mkdirat,unlink,unlinkat,rename,renameat,renameat2,symlink,symlinkat,link,linkat -o /tmp/tst-host-metrics/strace-liveproof.log /home/nea/ensemble-src/.venv/bin/python tests/scripts/metric_alerts_live_proof.py` — rc=0.

Real output (16 metrics with REAL values, FIRING → RESOLVED, 2 persisted rows):
```
ensemble_disk_size_bytes 246918062080
ensemble_disk_used_bytes 161206980608
ensemble_disk_avail_bytes 85694304256
ensemble_disk_used_ratio 0.652876420825666
ensemble_mem_total_bytes 12533518336
ensemble_mem_available_bytes 10238603264
ensemble_mem_used_ratio 0.1831022232128005
ensemble_swap_used_bytes 585904128
ensemble_swap_used_ratio 0.06820825014507778
ensemble_load1 1.79
ensemble_load5 1.85
ensemble_load15 2.6
ensemble_cpu_count 16
ensemble_pressure_cpu_some_avg10 0.9
ensemble_pressure_memory_some_avg10 0.62
ensemble_pressure_io_some_avg10 14.04
FIRING transition: ... kind='firing', value=0.652876420825666, at=10.0, duration_s=None, description='volume at 65.29% used (79.8 GiB free)'
RESOLVED transition: ... kind='resolved', value=0.652876420825666, at=20.0, duration_s=10.0, description='volume at 65.29% used (79.8 GiB free)'
PERSISTED: resource-exhaustion major volume at 65.29% used (79.8 GiB free)
PERSISTED: resource-exhaustion minor volume at 65.29% used (79.8 GiB free)
LIVE-PROOF: PASS
```
Independent verification of the temp store (`/tmp/tst-host-metrics/liveproof-tmp/tmpruab4yce/proof.db`):
- `anomaly_reports`: **2 rows** — `{"agent_id": "host-metric-alerts", "instance_id": "daemon:host-metric-alerts", "category": "resource-exhaustion", "severity": "major", "outcome": "accepted", "suspected_cause": "metric ensemble_disk_used_ratio gt 0.5 held for for_s 10s"}` and the same identity with `"severity": "minor"` (RESOLVED forced minor) and `"suspected_cause": "... fell back under gt 0.99 (resolved)"`.
- `anomaly_clusters`: **1 row** — `tree_root_instance_id='daemon:host-metric-alerts'`, category `resource-exhaustion`, `report_count=2`, `max_severity='major'`.
- The rows carry the bridge's synthetic-daemon identity and `outcome=accepted` — i.e. they went through the REAL `emit_lane_anomaly` → `AnomalyService.accept_report` path, not a stub.

No daemon contact / no writes outside temp:
- Script audit: the only write surface is `tempfile.mkdtemp()` (+ SQLite inside it); no `systemctl`/`subprocess`/`socket`/`http`/`kill`.
- strace: **0** write-mode opens (`O_WRONLY|O_RDWR|O_CREAT`) outside `/tmp/tst-host-metrics/liveproof-tmp`, and 0 mkdir/unlink/rename outside it (excluding `/dev/*`, `/proc/self`, pipes/sockets). All writes: `proof.db`, `proof.db-journal`, one `data-gym-cache` entry — all under TMPDIR.
- Running daemons untouched: live `ensemble-prod` PIDs 1858849/1858850 and demo 1855779/1855862 have IDENTICAL start times before and after (06:31:50/06:31:51 and 06:30:42/06:30:43); no restart. `/home/nea/agents-ensemble/current` mtime 06:07:40 predates the run. Tip worktree `git status` clean after the run.

## 8. Release truth (read-only)

`git ls-remote origin refs/heads/latest refs/tags/v0.32.46 'refs/tags/v0.32.46^{}'`:
```
3b50688ccc51a5afcc23aeb354446ff442094232  refs/heads/latest
13bb18540084875ebae337d0afefc761ee089466  refs/tags/v0.32.46
12f8ab4973fda3a914b21f349a645877dcd2485a  refs/tags/v0.32.46^{}
```
- **Tag exists and peels EXACTLY to the lane tip `12f8ab497`** — the dispatch's fail condition (missing tag / differing peel) is NOT met.
- **Observed deviation from the dispatch snapshot (not a failure condition): `refs/heads/latest` is no longer `12f8ab497` — it moved to `3b50688cc` ("! New version 0.32.47"), a DESCENDANT of the lane tip (`git merge-base --is-ancestor 12f8ab497 3b50688cc` = YES; the sched-metric lanes + v0.32.47 landed after this lane). The lane's change is contained in `latest`; nothing was rewritten or force-pushed.
- Stage tree `/home/nea/agents-ensemble/releases/v0.32.46` exists; `manifest.json`: `version=v0.32.46`, `binary_version=0.32.46`, `staged_at=2026-12-10T11:48:11Z`, **`source_commit=12f8ab4973fda3a914b21f349a645877dcd2485a`** (= tag peel), `pipeline_scripts_floor_commit` == `pipeline_scripts_rev` == `5c301fea1…`.
- Payload integrity: `binary_sha256` and `launcher_sha256` MATCH the manifest; shipped `scripts/upgrade/executor_family.sh`, `scripts/upgrade/lib.sh`, `scripts/maintenance/worktree_retire.py` and the `daemon/plugin_subsystem` slice are byte-identical across manifest == stage == tag blobs (`ALL-MATCH` on every entry checked).
- Live `current` → `releases/v0.32.42`, manifest `version=v0.32.42` — **staged, NOT promoted, as expected**.

## 9. Not-verifiables (volunteered, not silent)

1. **Full daemon boot / lifespan wiring** (`daemon/api.py`: loop capture, `bind_service_resolver`, unbind at shutdown): only a SOURCE pin + import smoke exist; the version-pin test imports `daemon.api` but httpx `ASGITransport` does not run the lifespan, so the wiring was never executed in a real `create_app` boot.
2. **Production PostgreSQL anomaly path**: all persistence evidence is temp SQLite through the real `accept_report`; PG not exercised.
3. **Real 10 s sampler cadence over multiple ticks**: debounce/cooldown/UNKNOWN timing proven with an injected clock only.
4. **`resolve_anomaly_service` transitive walk** through the real manager→job-service chain: the live proof binds a DIRECT service resolver, so the walk itself was not exercised.
5. **A live `/metrics` HTTP scrape carrying F25**: impossible on this host without deploying — the running daemon is v0.32.42, which predates F25. Evidence is the fresh-interpreter render.
6. **Bridge done-callback with a raising future**: not drilled (`emit_lane_anomaly` swallows internally).
7. **Concurrent `evaluate()` from two threads**: not tested (sampler single-threaded by contract).
8. **Anomaly accept-path rate gates under volume**: not exercised.
9. **The staged binary was not executed** (staged, not promoted — out of scope); only its hash + payload were verified read-only.
10. **`ENSEMBLE_METRICS_ENABLED` exposition-gating posture**: not exercised live; the boot-log statement is source-pinned only.
11. The `host_metrics_alert_behaviors` pack + its PACKS.md row live in THIS worktree (untracked/modified); they are not yet on `origin/latest` — the integration owner must carry them.

## 10. Artifacts

- Logs: `/tmp/tst-host-metrics/tip-metrics.log`, `base-metrics.log`, `tip-failing-nodes.txt`, `base-failing-nodes.txt`, `liveproof-output.log`, `strace-liveproof.log`, `behavior_harness.py`, `apply_mutant.py`
- Live-proof temp store: `/tmp/tst-host-metrics/liveproof-tmp/tmpruab4yce/proof.db`
- New pack: `test/packs/host_metrics_alert_behaviors.py` (registered in `.agents/tester/PACKS.md`, tagged `sonic`)
