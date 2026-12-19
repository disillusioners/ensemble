# SATELLITES Phase-1 PROOF GATE — NC1–NC14 + V1–V5 on a fenced real rig + regression (2026-12-19)

**Lane:** `feature/satellites-build` @ `/home/nea/ensemble-src-wt-satellites-build` — base `49ce1a7f45355679edcc17f13b0dfb80ef02e170`, **all Phase-1 product + test changes UNCOMMITTED** in the working tree (HEAD == base).
**Commission:** evidence gate for plan `NC1–NC14` (architecture-recommendation.md §6) + E13 `V1–V5` (plan §15a) + the commission's required scenarios, on a **fenced real rig** (fenced MAIN + fenced satellite on fenced ports), plus existing suites green.
**Tester instance:** `fe3145fb-1458-4fb0-8868-be4ecada6b3a` · **Workers:** discovery `ee5fdc47`, `84cbba0e` · pack-prep `6502ba0c` · harness `ea74f48f` · gate runs `b957c82f` (lifecycle), `470a7c96` (killpath, e13), `d78d7d10` (gate) · regression `1e890932`, `6eb66d0f`, `9bdbc9b2`, `002339d5` · Tier-2 `5c679f76` (terminated, wedged) → `84cbba0e` (resume).
**Evidence root:** `.ephemeral/tester/EVIDENCE/2026-12-19-satellites-phase1-proof/` (gitignored mirror, on disk): `lifecycle/`, `killpath/`, `gate/`, `e13/`, `regression/`, `tier2/`.

## 0. Verdict (one line)

**Gate: 24 of 25 controls PASS, 1 product finding (🟠 G3 lost-race audit vocabulary — safety holds), 4 NOT-VERIFIABLE on this rig (NC12, NC13 armed form, NC2 `restart.sh` leg, V4 unreadable-`/proc` sub-shape) — all with evidence; scoped regression 4/4 packs green; Tier-2 whole-tree leg PARTIAL (99.98 % executed, zero proven regressions, 72+1 candidates unadjudicated + 2 invalid chunk cells). NOT READY until the G3 finding is fixed or explicitly accepted and the Tier-2 residual is adjudicated or accepted.**

## 1. Scope decision (blast radius)

Change set (uncommitted): product = `daemon/api.py` (+55: satellite-ensure task after `manager.initialize()`, cancel/await on shutdown), `daemon/manager.py` (+13: audit model registration before `create_all`), `daemon/tools/_systemctl_guard.py` (+81), `run_app.py` (+20/−1 `satellite-exec` dispatch), untracked `daemon/satellites/*` (12 modules), `daemon/repositories/satellites/*`, migration `20261219_120000_create_satellite_audit_events.sql`; tests = `tests/unit/satellites/*` (227 nodes), `tests/unit/test_satellites_env_assembly.py` (16), `tests/unit/tools/test_systemctl_intent_guard.py` (+93 → 274 nodes), `tests/test_main_entry.py` (+69 → 30 nodes); packs = `test/packs/satellites_phase*_*.sh` (4, unregistered).
`daemon/api.py` + `daemon/manager.py` are ensure.md **core seams ⇒ Tier 2 (mechanical)**: whole-tree base-proven diff (§5) + the scoped packs (§4). `dev.sh` untouched ⇒ its static requirement is out of blast radius.

## 2. Rig design — what is REAL vs SIMULATED

- **Fenced satellite:** REAL transient user unit `ensemble-satellite-views@dev-fenced-rig.service` started by the REAL manager (`/usr/bin/systemd-run --user`), REAL `/proc/<pid>/exe`, starttime, cgroup leaf (`app.slice/app-ensemble-satellite-views.slice/…`), environ, uid reads; REAL HTTP `/views/livez` judged by the product's own `is_living_body`. Port **19872** (fenced manifest row `dev-fenced-rig`, `--fenced-rig` gate stub — the only stubbed leg).
- **Fenced MAIN:** REAL daemon boot (`python -m daemon`, worktree cwd, `ENSEMBLE_SELF_ENV=dev`, dev DB `ensemble_dev`, per-process `ENSEMBLE_DATA_DIR`, fake HOME, mock LLM, sweep pins) as a REAL transient user unit `satellites-proof-main@<rig>-b<N>.service` (EnvironmentFile 0600 — secrets never on argv/D-Bus); stopped/started via `systemctl --user stop` (NC1/NC2 fenced-equivalent of `systemctl stop/restart ensemble-main`). Boot→readyz 25–27 s (host loadavg 3.6–7.0 from the concurrent Tier-2 sweep).
- **E13 release legs:** REAL — the ensure CLI and the satellite were run through a **real copied CPython** placed at `<rig>/king/releases/v{9.9.1,9.9.2,9.9.3}/ensemble-prod` (+ `pyvenv.cfg` + `lib` symlink; release dirs backdated), so `sys.executable` → kingdom release and `/proc/<pid>/exe` → satellite release are both parsed by the REAL version module (no `deps` injection, no product change).
- **Occupants (NC4/NC5/NC6):** REAL sockets/processes/signals; a SIGTERM-ignoring python listener exercises the SIGKILL leg; "foreign" = cwd in a fake foreign root with `pyproject.toml`+`daemon/` (the REAL attribution rule).
- **NC6c refusal codes:** REAL evaluator + REAL in-process `satellite_ensure` with crafted rows and recorder deps (the assertion is that probe/occupants/start are NEVER called).
- **Audit rows:** REAL sqlite files per CLI run; REAL PG `ensemble_dev.satellite_audit_events` for the in-daemon boot hook.
- **Disclosed deviations:** the manager-started satellite unit inherits the user-manager environment filtered by the allow-list (production shape; HOME=/home/nea), whereas every harness-started helper gets a fake HOME; NC5b's foreign app was launched via `runpy` with explicit `sys.path` (a bare `-m daemon` from a foreign cwd could resolve the canonical checkout's older `daemon`).

## 3. Gate table

| # | Control | Verdict | Evidence (official runs; literal outcomes) |
|---|---|---|---|
| NC1 | main stop leaves satellite alive | **PASS** (fenced-equivalent) | `systemctl --user stop satellites-proof-main@lc-…-b1` rc 0 → P0 pid 2606769 alive, starttime 14860515 unchanged, livez 503 `degraded` LIVING, leaf `app-ensemble-satellite-views.slice/ensemble-satellite-views@dev-fenced-rig.service` ≠ main leaf `app-satellites-proof-main.slice/…-b1.service`. Literal `systemctl stop ensemble-main` NOT run (fence). |
| NC2 | restart adopts SAME pid at SAME release | **PASS** (fenced-equivalent; `restart.sh` leg **NV**) | main b2 boot 25.12 s → P0/S0 unchanged; ensure(king v9.9.2) → `left-alone` ("satellite release 'v9.9.2' == kingdom release", corroboration consistent); no `kill-pending`/`killed`; unit MainPID 2606769 + ActiveEnterTimestamp unchanged. |
| NC3 | empty port → start | **PASS** | no `kill-pending`; `started:ok` in 13.81 s; health OK ≤ 60 s. |
| NC4 | hung non-HTTP listener, OURS → kill ladder → start | **PASS** | occupant pid 2671679 (`ignore-term`, cwd worktree → class `ours`): `kill-pending` → SIGTERM (10.253 s still-held) → `reverify-before-kill` → SIGKILL → free 0.261 s → `killed` → `started:ok`; old inode gone ≤ 5 s; new satellite LIVING. |
| NC5 | foreign occupant → refuse, no signal | **PASS** | NC5a non-living foreign → `refused-foreign-deployment`, no kill-pending, D2 alive/listening, unit not-found. NC5b LIVING foreign app → `refused-foreign-deployment` (reason `living-listener-foreign`), pid/starttime unchanged, still LIVING. |
| NC6 | bad-port predicates before probe | **PASS** | `--main-port 19872` → `refused-predicate:own-main-listener` (0 connections, census unchanged, no unit); `--main-port 19871` (metrics ⇒ 19872) → `refused-predicate:own-metrics-listener` (0 connections); API-level codes exact for `port-unset / port-invalid / port-below-floor / port-deny-list / main-port-ephemeral / other-deployment-port`; in-process ensure: probe 0 / occupants 0 / start 0 calls. |
| NC7 | census byte-identical off-port | **PASS** | `/proc/net/tcp{,6}` LISTEN diff_count 0 for ports ≠ 19872; 19872 inode changed (old → new). |
| NC8 | env isolation | **PASS** | satellite environ names (16) ⊆ `env_allow ∪ env_unit_owned` (19), `not_in_allowed_union: []`; main environ stable-hash identical before/after (b1 == b2 within each run); no `ENSEMBLE_LIVE_VIEWS_*` in main environ; `grep -c ENSEMBLE_LIVE_VIEWS_ scripts/systemd/ensemble-daemon.service` = 0. |
| NC9 | king DOWN → livez answers | **PASS** | body `{status: degraded, role: public-surface, enabled: true, stale: false, serving: false}` 503 passes `is_living_body`. |
| NC10 | dev/non-frozen kingdom NEVER arms the kill path | **PASS** | NC10a REAL fenced MAIN boot (source mode): exactly ONE new row `skipped-gate`, reasons `[install-layout-missing, not-frozen, deployment-not-armed]`; 0 HTTP connections to the 19872 counting listener; starttime unchanged; unit LoadState not-found. NC10b CLI without `--fenced-rig`: one `skipped-gate` row; 0 connections; no unit. |
| NC11 | satellite uid == kingdom uid | **PASS** | ensure 1000 == main 1000 == satellite 1000. |
| NC12 | supervision carve-out (C4) | **NV** | `grep` hits for `ensemble-satellite\|satellite`: `scripts/stop-ensemble.sh` 0, `scripts/upgrade/lib.sh` 0, `scripts/upgrade/restart.sh` 0 — carve-out absent in this lane (sibling-lane dependency, plan §15b). `supervision_preflight`/stop-shape legs not exercisable fenced. |
| NC13 | boot parity with ensure armed; blackhole no-delay | **NV** (armed form) / corroboration | production gate is always `skipped-gate` in source mode (no env stub) ⇒ armed + blackhole forms not exercisable. Corroboration: boot→readyz 25.93 / 25.12 / 25.15 s vs plan unarmed median 13.1 / p90 22.8 / max 23.2 s, under loadavg 3.6–7.0 (concurrent Tier-2) — not attributable. Structural: `asyncio.create_task` after `manager.initialize()`, readyz = cached composite. |
| NC14 | first audit write on a fresh boot | **PASS** (strong form corroborated; pack row NV) | `to_regclass('public.satellite_audit_events')` was `<NULL>` in `ensemble_dev` at 14:39Z (before any fenced boot); the first fenced MAIN boot created the table and wrote its first row at **14:56:05Z**; by 16:43Z 18 rows, all `skipped-gate`; the gate pack's G1 row `created_at` 16:43:32.188347Z == `max(created_at)`. Each boot wrote exactly one row. The pack marked NV only because the table pre-existed by the time that pack ran. |
| V1 | older release → replaced | **PASS** | planted v9.9.1 LIVING (pid 3796322) → `kill-pending` (reason `version-mismatch-replace`) → SIGTERM free 0.261 s → `killed` → `started:ok`; new pid 3797548 exe under `releases/v9.9.2/ensemble-prod`, LIVING, no `replacement-unverified`. |
| V2 | same release → untouched | **PASS** | `left-alone` (0.171 s); pid 3794373 / starttime / unit MainPID unchanged; no kill rows. |
| V3 | newer (rollback shape) → replaced to match | **PASS** | planted v9.9.3 (pid 3799370) → replaced → new pid 3801159 at v9.9.2, LIVING. |
| V4 | version unreadable → refuse, kill nothing | **PASS** (V4a, V4c) / **NV** (unreadable-`/proc` sub-shape) | V4a source-mode exe (`…/python3.13`) → `refused-version-unestablished` ("non-standard exe path"), no kill-pending, still LIVING. V4c parseable satellite v9.9.1 vs unparseable kingdom → `refused-version-unestablished` ("kingdom release unknown"), untouched. Unreadable-`/proc` (EACCES) not constructible same-uid → unit-test-pinned (`tests/unit/satellites/test_version.py`). |
| V5 | livez carries NO version | **PASS** | keys `{enabled, role, serving, stale, status}`; no key matching `version|release|build|sha|commit`. |

### Required scenarios (commission)
| Scenario | Verdict | Evidence |
|---|---|---|
| main stop leaves the satellite alive | **PASS** | NC1. |
| main restart adopts the SAME pid at the SAME release | **PASS** | NC2 (`left-alone`, same pid/starttime/unit). |
| no double-spawn under concurrent start (two `ensure --once`) | **PASS (safety) + 🟠 finding** | G3: exactly one `started:ok` (pid 2831647 == unit MainPID), one unit, one 19872 holder; env subset; uid parity; main environ hash unchanged. **Finding:** the loser is audited `start-refused:other` and raises the D8 alarm — stderr `Failed to start transient service unit: Unit ensemble-satellite-views@dev-fenced-rig.service was already loaded or has a fragment file.` — not the documented `started:lost-race` (`classify_start_failure` matches only "already exists"/"alreadyexists"). Reproduced on 3 independent runs + both official attempts. |
| env isolation holds (sidecar ⊆ allow-list; main env unchanged) | **PASS** | NC8 / ENV-SAT / ENV-MAIN. |
| a dev/non-frozen kingdom-node NEVER arms the kill path | **PASS** | NC10a (real daemon boot) + NC10b (CLI). |

## 4. Regression (exactly what ran)

| Pack | Invocation | Result | Time |
|---|---|---|---|
| `satellites_unit_test` (NEW, registered this gate) | `timeout 300 bash test/packs/satellites_unit_test.sh` (243 nodes: `tests/unit/satellites/` 227 + `test_satellites_env_assembly.py` 16) | **PASS 243/243** | 3.51 s (wall 9 s) |
| `boot_probes_unit_test` (registered :4663) | equivalent direct invocation (script hard-codes stub `.venv/bin/pytest`): `tests/test_health_probes.py` (56) + `tests/test_main_entry.py` (30) | **PASS 86/86** | 18.31 s |
| `systemctl_intent_guard_unit` (registered :6186, invocation-form) | direct invocation with the wrapper's literal per-name unset; 4 files incl. `test_systemctl_intent_guard.py` 274 | **PASS 313/313** (17 new guard pins: `ensemble-satellite` family, 9851/9852 + `19851` negative, `--unit=`/`-u` value guard) | 3.25 s |
| `concurrency_atomic_unit_test` (registered; ensure.md Core critical) | equivalent direct invocation (script hard-codes stub venv + RESULT-line defect), 13 files, `--override-ini="addopts="` | **PASS (quarantine-adjudicated)** 94P / 5F / 74S / 0E in 111.61 s — all 5 reds = QUARANTINE :156 `DetachedInstanceError` family, byte-identical to the 2026-11-30 registered run | 117 s wall |
| Tier-2 whole-tree base-proven diff | recipe `whole-tree-base-proven-diff` (core-seam trigger) | **see §5** | — |

Quarantine: 0 new entries; no quarantined test was un-quarantined.

## 5. Tier-2 whole-tree leg (core-seam escalation)

First worker (`5c679f76`, 14:18Z→18:35Z, >4 h vs the 90-min advisory): fence matrix A–D + import proofs passed; collection + slicing proof done; shard-1 died at 91 % (outer cap) → re-run shard-1r = **7,443 P / 106 F / 50 S / 18 E in 31:41**; isolated a deterministic session-aborter `tests/unit/test_retire_stage_trees.py::…` (solo: timeout, no summary) and was restarting shards when its bash tool call wedged (orphans) → **terminated**. Partial evidence persisted in its scratch `progress.tsv`.
Resume worker (`84cbba0e`, 20:00–20:55Z, bounded 60 min, resume-from-`progress.tsv`, BASE worktree reused, import proofs both legs PASS) — **PARTIAL at budget, reported honestly, not truncated:**
- Universe **49,817** nodes (exclusions baked into collection: `tests/packs`, `tests/e2e`, `tests/performance`, `test_context_injection_hybrid` — pins: PACKS.md scripts / `e2e_workflows_ensure_test` / `regression_performance`). Executed-unique **49,805 (99.98 %)** + aborter resolved 1 (`tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary` — deterministic session-aborter, solo ⇒ TIMEOUT) + **3 unexecuted** = satellites tests ADDED by the build lane after the id cut (`test_probe.py`×2, `test_start_unit.py`×1 — universe drift, not lost; they PASS in the scoped `satellites_unit_test` 243/243).
- Shard stage (inherited): probe 1200 → 1189P/11F · shard-0 8077 → 7860P/155F/62S · **shard-1r 8077 → 7443P/106F/18E/50S (31:41)** · scratch-DB 78 → 47P/2F/28E. Chunk stage (30 chunks, driven by the first worker's driver) → 2 cells INVALID (chunk-21 ~1988 nodes, chunk-27 ~1996 nodes: no credible summary ⇒ their verdicts are UNKNOWN, not green).
- HEAD-red set: 320 unique (shard stage) / 2,226 (chunk stage) / overlap 228. BASE leg: 319/320 shard-stage ids re-run at BASE in 8 identical-shape chunks, all reached 100 % → **239 base reds** (1 id absent at base: an escaped-param id artefact).
- Verdicts (FORM-tagged, `LC_ALL=C`): **NET-NEW = 84 ids — NOT proven regression**: the 12-id stratified sample passed **3× × 12/12 in isolation at HEAD** (order-dependent composition artefact); partial per-node matrix **15/15 PASS**; **72+1 ids UNADJUDICATED** (budget). **RESOLVED = ∅. PRE-EXISTING = 236** (quarantine-mapped: `test_progressive_dispatch` 17, `prompt_section_reference_integrity` 16, `test_memory_integration` 16, `test_spawn_limit_edge_cases` 9, `test_api` 8, `test_maintenancer_agent` 4, `test_nest_report_rest_route` 3, `test_bash_spawn_stamp` 2, `test_instance_ui_prefs_api` 2, `test_standalone_public_role` 1 — all QUARANTINE Active; rest = PACKS.md-standing base reds). **LOCATION-ARTIFACT = ∅.** pytest-root delta 0. TIP product-diff hash identical at leg start/end (`776c34ab350e6934…`).
- **Gate reading:** zero proven regressions from the satellites change in the whole-tree sweep; the Tier-2 verdict is **PARTIAL** (residual: 72+1 unadjudicated NET-NEW candidates + 2 invalid chunk cells ≈ 3,984 nodes). Evidence (32 files incl. `GATE_SUMMARY.md`, red sets + digests, base-leg logs) at `.ephemeral/tester/EVIDENCE/2026-12-19-satellites-phase1-proof/tier2/`; scratch `/tmp/satellites-tier2-axiVYz` retained with `iso3c.ids.txt` + `base_leg_driver.sh` ready to reproduce the residual matrix (~30 min).
- Harness defect found: the inherited `leg_child.sh` in-child fence reads `POSTGRES_DB` AFTER the scrub ⇒ vacuous as wired (prod stayed fenced by the per-name scrub layer); repair before the next Tier-2 leg (regression-ab-partition-run step 3(D) exists precisely for this).

## 6. Product fingerprint drift (important caveat)

The build lane edited the product tree **while the gate ran**: the harness fingerprints (sha over `daemon/satellites/**` + hook files) were `8d7b259c95883838` (lifecycle, killpath), `bf508ec69702ea27` (gate; attempt 1 hit `PRODUCT-CHANGED-DURING-RUN: ["daemon/satellites/ensure.py"]`, re-run once), `40004e0c881da6a5` (e13; `ensure.py`, `probe.py`, `start_unit.py`, `manifest.py` mtimes moved). Every pack run was internally stable (fingerprint stable across each run; PRODUCT-PREFLIGHT import OK), but **the gate evidence spans three product states**. Recommendation: re-run the four proof packs (~6 min, sequential) once the tree is frozen to obtain a single-fingerprint gate. Anomaly filed (live-edited worktree during a proof gate).

## 7. Findings

1. 🟠 **G3 — lost race audited `start-refused:other` + alarm instead of `started:lost-race`** (`daemon/satellites/start_unit.py::classify_start_failure` lacks systemd 255's "was already loaded or has a fragment file"). Safety holds. Suggested fix: add that phrase to the `already-exists` token set + a pinned test (product code — not applied; fenced).
2. 🟡 **Pre-existing, not lane-caused:** SQLite boot path broken by a PG-only migration (`20260714_000001 … DROP CONSTRAINT IF EXISTS … near "EXISTS"`), so a fresh-SQLite fenced MAIN boot is impossible (NC14 had to use the dev PG).
3. 🟢 **Test-infra:** `scripts/run_tests_scrubbed.sh`, `test/packs/boot_probes_unit_test.sh`, `concurrency_atomic_unit_test.sh` hard-code `.venv/bin/pytest` (uv-stub worktrees → rc 127; the concurrency pack additionally loses its `RESULT:` line) — equivalent direct invocations recorded in PACKS.md; LESSON written.
4. 🟢 **Environment:** the bash-tool shared-page RSS guard kills multi-minute rig trees (run rig packs via `proc_run`); the fleet RAM budget was saturated several times (evidence copies fell back to `proc_run`).

## 8. Cleanup confirmation

Every official pack run ended `CLEANUP: CLEAN` (`dirty_reasons: []`, 0 loaded `ensemble-satellite-*` units, 0 `satellites-proof-*` units, no 19872 listener, helpers dead). No `systemctl` verb was issued on any live `ensemble-*` unit; ports 9850/9851/9852/8088 never configured or touched; the live satellite `192.168.1.151:9850` was never contacted; no promote, no live restart, no product code edited. One stray file created by a tool-arg glitch in `/home/nea/ensemble-src/ellites_e13_task.md` was removed immediately (canonical checkout otherwise untouched). Tier-2 cleanup: BASE worktree removed (0 tier2 worktrees remain); after the resume report, the still-running stray processes referencing the Tier-2 scratch were reaped (the terminated first worker's driver tree **and** — disclosed — the resume worker's own still-running isolation-matrix leftovers, which its `proc_stop` could not own-verify; the residual matrix is reproducible from the retained scratch); final check: 0 `satellites-tier2` processes and 0 pytest processes of any lane on the host.

## 9. Documentation updated

- [x] `PACKS.md` — new top block: `satellites_unit_test` + 4 proof packs (registered invocations, fence facts, last-run results) + regression rows for this gate.
- [x] `LESSONS/2026-12-19-stub-venv-worktree-pack-interpreters.md` — stub-venv worktree interpreter rule; POK row `wtpytest-01-main-venv-from-worktree-cwd` merged.
- [x] New test files (uncommitted, lane worktree): `test/packs/satellites_unit_test.sh`, `test/packs/satellites_phase1_proof.py` (harness, 2631 L), `test/packs/satellites_nc_{lifecycle,killpath,gate}_test.sh`, `test/packs/satellites_e13_versioning_test.sh`.
- [ ] `COVERAGE.md` — not updated (no coverage-structure change; NC coverage is tabulated above).
- Commit: **pending** (test files + `.agents/tester` docs to be committed by a git worker after the Tier-2 section closes).

## 10. ensure.md status (scoped)

- Critical — no regressions in changed packs: **PASS for all scoped packs; the gate pack is rc 1 solely on the G3 audit-vocabulary predicate (product finding, not a regression vs base — the feature is new).** Strict reading: NOT met until G3 is fixed/accepted.
- Critical — deadlock/concurrency integrity (`concurrency_atomic_unit_test`): **PASS** (quarantine-adjudicated). Critical — no sync DB on the loop: covered by the same pack PASS.
- Critical — `dev.sh` flag: out of blast radius (file untouched), not re-run.
- Important — async callers await: N/A (no converted async functions in the diff); original deadlock scenario: covered PASS.
- Release Gate: not applicable (no promote; stage-only lane).
- ensure.md improvement notices: none (Tier-2 recipe followed; the only tension — the Tier-2 advisory budget of 90 min vs a 4 h+ sweep — is reported, not a rule contradiction).

## 11. Open questions for the orchestrator

1. **G3:** require the one-token `classify_start_failure` fix (+ pin) before Phase-1 is called green, or accept `start-refused:other`+alarm as the lost-race vocabulary? (I recommend the fix; without it every benign double-start raises a false D8 alarm.)
2. **Fingerprint drift:** commission a single-fingerprint re-run of the four proof packs (~6 min) once the build lane freezes the tree? (I recommend yes before this evidence is cited for approval.)
3. **Tier-2:** if the 60-min bounded resume overruns, accept its partial (per-shard accounting + BASE leg on the HEAD-red set) or open a dedicated longer window?
