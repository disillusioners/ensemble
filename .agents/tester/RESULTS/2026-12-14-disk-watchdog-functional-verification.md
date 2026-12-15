# Disk-Watchdog — Functional Verification (feature/system-disk-metric-alert)

**Date:** 2026-12-14 (UTC)
**Test leader:** tester
**Targets:**
- tested tip: `0ec69addd23d29a43e3cb847c84d937bfff2ccf2` (7 commits incl. `70a1448df` build)
- lane head at end of campaign: `9b8ee2d7a70d10f388bc1c2fb3acda1beb5fcd4b` (1 commit ahead; delta assessed separately)
- base: `3be491bd29e2b19c78ab9a6b15c8501282900424` (origin/latest at feature cut)
**Change set:** 65 files — 28 production, 2 migrations, 34 tests, 1 agent meta
**Method:** all execution delegated to worker instances; each worker received exactly one skill. Feature worktree was never written to; all scratch trees detached under `/home/nea/.ens-scratch/`.

---

## 1. Verdict

**FUNCTIONALLY CORRECT on the happy path; NOT READY as-is.** Six of seven requested verification legs pass with concrete evidence. One real defect is invisible to the suite, one lane hygiene obligation is unmet, and one live-dispatch safety incident occurred during the boot smoke (no damage detected).

| Severity | Finding | Owner action |
|---|---|---|
| 🔴 | Live-dispatch incident during boot smoke (real `kind=disk-cleanup` commission enqueued + picked up; instance terminated in error, **no deletion detected**). Anomaly `0b6a4bb1-e08a-468e-bc37-2dc27e469bde`. | Test-harness fix, not a feature defect. See §9. |
| 🟠 | `daemon/api.py:4541` `_all_specs + [_disk_watchdog_spec]` → `TypeError` swallowed by fail-soft `except` (4547-4548); disk-watchdog engine JobSpec is **never registered** on a normal boot; no test drives the boot path. Still present at `9b8ee2d7a`. | Fix: `(_disk_watchdog_spec,)`; add the boot-concat pin. |
| 🟠 | Lane edited 2 sealed files (`daemon/sources/registry.py`, `daemon/constants.py`) without re-pinning `SEALED_SHA_BASELINES`; seal tripwire red at base AND head (4 stale rows). | Re-pin, do not disable. |
| 🟠 | `psql -f` on `20261213_171500_add_source_configs_system_owned.sql` executes **both** UP and `-- DOWN` sections (add-then-drop). Migration files are only safe through the runner's UP/DOWN split. | Operational note for deploy docs. |
| 🟡 | Mock-audit blind spots F4/F5/F9/F10 (source-text pin, `_FencesWithProbe` substitution in `run_now`, K4a static pins evadable, always-sample stub on success paths). | Invite follow-up tests. |
| 🟡 | Arming default (`ENSEMBLE_DISK_WATCHDOG_ENABLED` unset → armed) is pinned only by a source-string assertion; no behavioural pin. Queue-pause safety is not pinned at all. | Add behavioural arming + queue-pause pins. |
| 🟡 | `disk_watchdog_watcher.active` has no PG server default (SQLite SQL has `DEFAULT 1`). Latent only — `storage.py:214` always supplies it. | Optional `server_default`. |

---

## 2. Scope decision

Full 7-leg scope **warranted** (new service package across 10 modules + 2 migrations + 34 test files). No reduction applied. Ad-hoc packs were used because PACKS.md held **no** disk-watchdog row at campaign start; they are registered in §11.

---

## 3. L1 — Unit suite at tip (`disk_watchdog_unit_test`, ad-hoc)

- Command: `timeout 300 env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<tree> <venv>/python -m pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider --tb=short`
- Result: **159 passed**, 1 warning, 22.98s, exit 0. Collected 159 / failed 0 / errors 0 / skipped 0.
- Import-resolution proof (the venv's editable `.pth` points at the feature worktree):
  `daemon.__file__ = /home/nea/.ens-scratch/dw-test-tip/daemon/__init__.py` and `daemon.services.disk_watchdog.__file__ = …/dw-test-tip/daemon/services/disk_watchdog/__init__.py`.
- HEAD verified `0ec69addd…`; `git status --porcelain` empty afterwards.
- Warning: langchain_core Pydantic-V1 / py3.14 UserWarning — pre-existing environment noise.

## 4. L2 — Sources/guard set at tip (`sources_guard_unit_test`, ad-hoc)

- Set: `tests/unit/sources/` (7 files) + `tests/unit/test_sources_pagination_regression_pin.py` (the `test_sources_*.py` glob matches exactly one file).
- Result: **82 passed**, 1 warning, 102.47s, exit 0. (Dispatch estimate "~48" was low; actual 82, within the 15–120 sanity band.)

## 5. L3 — Dual-side regression leg (Tier-1; base `3be491bd2` vs tip `0ec69addd`)

- Base worktree provisioned detached; `.env` copied **file-to-file** (mode 600, `git check-ignore` = `.gitignore:44:.env`), contents never read.
- Base-resolution proof: `daemon.__file__` under the base tree; NEW-SYMBOL check `import daemon.services.disk_watchdog` → `ModuleNotFoundError` (proves base content, not tip).
- D2 set (changed test files that exist at base) = 4 files; slicing proof: base 118 collected / tip 124 collected.
- Identical command both sides: `timeout 300 … pytest <4 files> -q -p no:cacheprovider --tb=no -rf`
  - BASE: 117 passed, **1 failed**, rc=1, ~20s
  - TIP: 123 passed, **1 failed**, rc=1, ~23s
- Node-level diff (`LC_ALL=C sort -u` + `comm`):
  - **NET-NEW: 0**
  - **RESOLVED: 0**
  - **PRE-EXISTING: 1** — `tests/unit/test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale`
  - Digests identical across sides: BARE-ID `c7e91156…`, GREP-FULL `3e1abb01…`
- `tests/unit/routers/*` not re-run (72 pre-existing identical failures proven in a prior pass — reusable fact).

## 6. L3b — Tier-2 whole-tree dual-side (mechanical escalation)

**Why:** the change set touches `daemon/api.py` and `daemon/manager.py`, both on ensure.md's mechanical core-seam list (`graph.py`, `manager.py`, `api.py`, `instance_messaging.py`, `task_processor.py`, `job_queue_service.py`). Tier 1 was therefore under-tiered; escalation is mechanical, not a judgment call.

Dispatched with (a) a hard resource gate — `df ≥ 8 GiB` and a live-daemon `readyz` check (the live daemon was `readyz=503` with checkpoint `pool_busy`), and (b) the doctrine's measured-rate projection gate (`> 90 min` projected ⇒ one re-scope, then DEFERRED-BUDGET rather than grinding).

### 6.1 Tier-2 result — **DEFERRED-BUDGET** (compliant stop, not a skip)

Three gates ran in order; the leg stopped exactly where the doctrine says to stop.

- **Resource gate: PASS.** `df` 8.2 GiB avail (threshold ≥ 8), live daemon `readyz=200` (the earlier 503 was transient `pool_busy`).
- **Collection: PASS both sides.** `--ignore=tests/packs --ignore=tests/e2e/test_context_injection_hybrid.py` → **base 47,459 / tip 47,700** collected (1304 deselected each), 169s / 159s. After the pre-exclusion registry (12 nodes from `tests/performance/test_message_api_cost.py`) → **47,447 vs 47,688**. Tip +241 nodes = lane-owned new tests, expected. Base-resolution proofs held (`daemon.__file__` inside each tree; tip at `9b8ee2d7a`).
- **Projection gate: FAILED — could not measure a viable rate.** Three probe attempts:
  1. 1500-node shard with `xdist -n auto` → **OOM-killed** (cgroup summed-RSS ceiling 1.9 GB; xdist is not viable on this 12 GB host under load).
  2. 1000-node shard, serial → `INTERNALERROR` `sqlalchemy.exc.InvalidRequestError: Table 'project_tags' is already defined for this MetaData instance`, reproducible at ≥~50 node ids (node-id argv sharding breaks SQLAlchemy metadata registration).
  3. Single-file run → PASS (19 passed) ⇒ the conflict is argv-shape specific, not a collection bug.
- **Projection:** at realistic serial 3–6 nodes/s, 47k nodes ≈ 130–260 min **per side** → **260–520 min both sides**, far over the 90-min advisory. One re-scope was attempted (serial fallback after the xdist OOM) and still breaches; a second would too.

**Outcome: `DEFERRED-BUDGET` — the whole tree, both sides, exceeds the 90-min advisory in every viable execution mode on this host.** Recorded per doctrine ("Projected OR actual breach → STOP + report + one re-scope"; "Never silently exceed"). Nothing was silently skipped: Tier-1 touched-area coverage stands (NET-NEW 0), and the collection itself proves the tree is collectible on both sides.

**Recommendation for the lane owner:** run the whole-tree gate on a host with ≥16 GB RAM and working xdist, or convert to **file/directory-based sharding** (pass paths, never node ids — avoids the `project_tags` conflict) with a worker cap of 4. The Tier-2 trigger itself is not discharged by this deferral: `daemon/api.py` and `daemon/manager.py` remain core seams in the change set.

## 7. L4 — Real-behaviour mock audit (the C1 question)

- **C1 class closed.** `FakeJobQueueService.enqueue` is `async def` and returns `SimpleNamespace(job_id="job-0001", …)` — a real non-empty id, so a sync caller now fails loudly. `test_c1_async_dispatch.py:57-73` pins `JobQueueService.enqueue` and `Actuator.dispatch_reclaim_lane` as coroutine functions. Empty-`job_id` phantom refusal is pinned (`:146-163`).
- Coroutine discipline: `enqueue` awaited via `asyncio.shield` (`actuation.py:189,412-416`); fire-and-forget tasks tracked in `_onloop_tasks` with done callbacks; `CancelledError` re-raised (`actuation.py:391-408,520-560`).
- **Blind spots (🟡):**
  - F4 `test_d2_tidier.py:135-144` — source-text pin (`up=False`/`Alerter(`/`emit(`); a stub retaining the strings passes.
  - F5 `test_run_now.py:63-112` — `_FencesWithProbe` re-implements `census_live_by_kind`/`check_census`/`pre_dispatch`, so production `Fences.pre_dispatch` composition is not exercised in `run_now` (mitigated by `test_fences` coverage).
  - F9 `test_k4a_static_pins.py:46-108` — text/AST greps; evadable via aliases/indirection/renamed env vars; scope limited to the watchdog package + tool.
  - F10 `test_b2_review_rounds.py` `_StubSampler` — success-path service tests always get a sample; failure branches covered only by `_BlindSampler`/`_NeverSampled`.
- K4a behavioural pins (`test_k4a_behavioral_pins.py:57-181`) prove the Actuator refuses absent/forged/stale/non-sustained verdicts and requires a minted token; they do not exercise CLI/manager/MCP/direct-queue bypass paths.

## 8. L5 — PostgreSQL path

The requested shape ("apply both migrations to PG") is **not the production PG path** and could not be executed literally:

- `20261213_161500_create_disk_watchdog.sql` uses SQLite dialect (`INTEGER PRIMARY KEY AUTOINCREMENT`) → `psql -f` fails at line 109: `ERROR: syntax error at or near "AUTOINCREMENT"`. Not a defect: `AUTOINCREMENT` appears in 15/154 migration files (SQLite-dialect migrations are the norm) and `daemon/migrations/runner.py:837` hard-gates `if "sqlite" not in str(self.engine.url): … return []`.
- Runner UP/DOWN split: `re.search(r"--\s*UP\s*\n(.*?)(?=--\s*DOWN|$)", …)` / `r"--\s*DOWN\s*\n(.*?)$"` → **`psql -f` runs both sections**; the runner extracts UP only.

**Real PG path verified instead (scratch clusters, socket-only, ports 15439/15440; prod 5432 never contacted):**

| Check | Result |
|---|---|
| `SQLModel.metadata.create_all(checkfirst=True)` for the 4 tables | ✅ created; second run clean no-op |
| PG tables/columns | `disk_watchdog_sample(id, mount, ts, size_bytes BIGINT, used_bytes BIGINT, avail_bytes BIGINT, used_ratio DOUBLE PRECISION)`, `…_lane_anchor(id, kind, population, dispatched_at, lane_ref)`, `…_watcher(id, instance_id, active BOOLEAN, created_at, updated_at)`, `…_alert(id, ts, severity, state, ratio, avail, payload JSONB)` |
| SQL↔model drift | `INTEGER` vs `BIGINT`, `REAL` vs `DOUBLE PRECISION`, `JSON` vs `JSONB`, `active INTEGER DEFAULT 1` vs `BOOLEAN` no default — documented dual-driver divergence, reported as real differences |
| `source_configs.system_owned` on PG | ✅ `daemon/manager.py:9772` `ALTER TABLE source_configs ADD COLUMN IF NOT EXISTS system_owned BOOLEAN NOT NULL DEFAULT FALSE`; behaviourally proven on a bare table |
| Additive / sentinel | pre-existing `pre_existing_probe(1,'keep-me')` intact after all operations; no DROP/TRUNCATE/DELETE in any UP section |
| Second run of migration 2 UP | fail-loud `column "system_owned" of relation "source_configs" already exists` ⇒ SQL is not self-idempotent; idempotency is runner/`checkfirst` mediated |
| `watcher.active` PG default | **absent**; omitting it violates NOT NULL (`null value in column "active" … violates not-null constraint`) → **latent only**, single write path `daemon/services/disk_watchdog/storage.py:214` always supplies `active=bool(active)`; model default `True` at `daemon/models/disk_watchdog.py:210` |

Scratch clusters torn down 3× (47 MB / 71 MB / 47 MB), sockets confirmed gone, `rm -rf` verified.

## 9. L6 — Boot smoke (live, armed, scratch substrate)

Substrate: source boot `python -m daemon` from `dw-test-tip` @ `0ec69addd`, scratch port **18080**, scratch PG 16 on **15440** (db `dw_boot`), freshly generated `SYSTEM_ENCRYPTION_KEY`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned, `ENSEMBLE_DISK_WATCHDOG_ENABLED` **not set** (default arming under test). Boot wall clock ~24–30s vs the 120s Boot SLO.

| # | Observation | Result |
|---|---|---|
| 1 | armed, samples ≥1, `up=1`, real `last_sample_age` | ✅ `[disk-watchdog] ARMED (mount=/, interval=10s, config_valid=True, sustain=300s)`; `disk_watchdog_sample` rows at 10s cadence (`used_ratio=0.979261`, `avail_bytes=5103988736`, `size=246918062080`). ⚠️ gauge `up` was **not directly readable** (`/api/metrics` 302/503 — auth), so `up=1` is inferred from the H6 path + armed status; samples are direct evidence |
| 2 | evaluator verdict + alert path | ✅ fired on a **genuine** breach (host 97.9% full) — see incident |
| 3 | bad mount `/nonexistent` ⇒ `up=0` + CRITICAL no-samples alert | ✅ `config INVALID: mount '/nonexistent' does not exist — degraded NEUTRAL`; sampler `FileNotFoundError`; critical alert "the watchdog is BLIND … (fail-closed on dispatch, fail-open on alert)"; `up=0`. Not silence |
| 4 | system-owned hourly backstop minted + started | ✅ `system_owned=true`, `status=running`, schedule `0 * * * *`, condition verbatim `{"op":"gte","type":"metric","metric":"ensemble_disk_watchdog_sustained_breach","threshold":1,"on_no_data":"closed"}` ⇒ reads `sustained_breach >= 1`, not an avail-bytes form |
| 5 | `task_schedule_cancel` AND `task_schedule_update(paused=true)` refused for an agent caller | ✅ both raise `SystemOwnedScheduleError` ("REFUSED — schedule 'disk-watchdog-backstop' … is SYSTEM-OWNED (protected)"); row unchanged. Verified at `daemon/services/scheduling_service.py::assert_system_owned_writable` with the operator override unset |
| 6 | dispatch commission final non-empty line | ✅ exactly `kind=disk-cleanup` (job_type=task, source=disk_watchdog, agent=maintenancer) |
| 7 | no subprocess/DSN/`--allow-db` in runtime path | ✅ zero hits in `daemon/services/disk_watchdog/` (comments only); `-X importtime` shows only stdlib/anyio transitive `subprocess` modules; the running service spawned no child process for its own work |

Secondary observations: the backstop adapter's immediate start failed at boot with `scheduling_service is not configured: source_registry missing`, then the adapter registered (`Adapter running: e1c6ad89…`) — independent boot-ordering issue, both fail-soft.

### 9.1 Incident (🔴 — harness-induced, no damage detected)

The host disk was genuinely at 97.9% (avail 5.10 GB ≤ 12 GB caution; ratio 0.979 ≥ 0.90 cap), so **default arming produced a real sustained breach** and the evaluator dispatched a real `kind=disk-cleanup` commission to `maintenancer` (lane_ref `6a104a31`) before the queue was paused. This violated the "never run a real reclaim lane" fence.

Blast-radius forensics (registry-vs-disk detector):

- `git worktree list` → **145 entries, 145 present, 0 missing** (includes the lane worktree, `dw-test-{tip,base,mut}`, `scripts-pin`, `stage-v3272`, `integrate-v0336`).
- Release dirs: 16 versions intact, `current → releases/v0.32.72`, over-retention intact (nothing evicted); `reclaim-archive/` untouched (last write Dec 13 13:23).
- Live system: `ensemble-main` active since 01:36, **NRestarts=0**, never contacted by the smoke.
- Disk: 6.7 → 9.7 GiB avail (Δ ≈ +3.0 GiB) attributable to scratch/tmp/cache; the host had already been draining since Dec 13 15:08 and was re-draining during the assessment.
- **What the commission actually did: it failed.** Replay log: `finalized job 6a104a31 … status=error … instance_was_terminal=True` + `NotFoundError`; task row deleted at 03:38:36. The dangerous path was reached but not carried to completion; **no deletion evidence anywhere**.

**Two defects in my own test conduct, recorded so they are not repeated:**
1. The smoke relied on ambient disk state as the breach input instead of injecting a synthetic threshold/fake mount. Any dispatch-capable watchdog smoke must **pre-pause the queue before arming**.
2. I ordered teardown before adjudication, deleting both scratch DBs and the daemon logs. Evidence was destroyed twice; "none detected" is therefore **bounded by detectability**, not a proof of zero.

Also surfaced: the live daemon's `readyz` was **503** (checkpoint `pool_busy`, recurring since 02:52) — pre-existing behaviour in the window of this campaign's load; live process untouched (`NRestarts=0`), but the campaign plausibly contributed load.

## 10. L7 — Mutation proofs (independent of the builder)

Each mutation: locate guard → baseline node GREEN → minimal executable mutation → non-empty `diff` → `py_compile` → same node RED → `git checkout --` + sha256 match + clean status.

| # | Guard | Site | Mutation | Node that went RED |
|---|---|---|---|---|
| 1 | rule-6, second lane inside 24h | `fences.py:215` | `< LANE_WINDOW_S:` → `if False and < …` | `test_fences.py::test_second_lane_inside_24h_refused` |
| 2 | census silence ⇒ UNKNOWN ⇒ refuse | `fences.py:318,338` | `return {}, f"census read/parse failed"` → `return {}, None` | `test_census_silence_is_unknown_never_none` |
| 3 | D1 cancelled-after-entry ⇒ anchor RESERVED | `actuation.py:601` | `if entered:` → `if False and entered:` | `test_d1c_cancelled_after_entry_is_unknown_and_reserved` |
| 4 | M12 scan-unreadable ⇒ refuse to mint | `service.py:950` | `if existing is _SCAN_UNREADABLE:` → `if False and …` | `test_m12_unreadable_identity_scan_refuses_to_mint` |
| 5 | M13 None reservation ⇒ refuse dispatch | `actuation.py:362` | `if reserved_anchor_id is None:` → `if False and …` | `test_m13_none_reservation_refuses_the_dispatch` |

All five: **PROVEN/RED**, restored byte-identically (`b1c6c122…`, `6d33a527…`, `0506315b…` per file), `git status --porcelain` clean.

## 11. L8 — Pre-existing seal tripwire (quarantined)

`test_the_seal_map_is_zero_stale` re-hashes `SEALED_SHA_BASELINES` and reddens on drift — deterministic, not flaky. 4 stale rows, **identical at base and tip**: `daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`, `daemon/constants.py`, `agents/leader/rule.md`. NET-NEW 0.

**Feature-contributed portion:** the lane changed `registry.py` and `constants.py` and did not re-pin them; the other 2 are pre-lane drift. At the moved head `9b8ee2d7a` all 4 are still stale. Quarantined as deterministic pre-existing; the durable fix is **re-pin, never disable**.

## 12. L9 — Defect: disk-watchdog JobSpec registration never completes (🟠)

- Failing expression: `daemon/api.py:4541` — `_all_specs = _all_specs + [_disk_watchdog_spec]`. `_all_specs` is a tuple (`build_observer_specs`/`compose_boot_specs` return `tuple(...)`); `[_disk_watchdog_spec]` is a list → `TypeError: can only concatenate tuple (not "list") to tuple`.
- Swallowed: `daemon/api.py:4547-4548` `except Exception: logger.error("disk-watchdog JobSpec registration failed: %s", _exc)` (site moved from 4555-4556 at `9b8ee2d7a`; expression unchanged).
- Consequence: `_engine_registry.aregister(_disk_watchdog_spec)` (4543-4550) never runs → the disk-watchdog engine `JobSpec` row is never created/updated; engine-level observability/management is silently lost. The watchdog mechanism itself still runs via the lifespan service, so user-facing capability is preserved.
- Reproduced in-process (`_all_specs + [spec]` → same TypeError), no daemon needed.
- **Why the suite is green:** `_all_specs` appears **only** in `daemon/api.py` (zero test hits); `compose_boot_specs` is exercised by `test_husk_recovery_diff_gates.py` but that composition never includes the disk-watchdog spec; `test_engine_job.py`'s 9 tests pin `build_disk_watchdog_spec` in isolation. `-k "jobspec or engine_job or register"` → 9 passed, 150 deselected. **BOOT-PATH COVERED: NO.**
- Minimal fix: `_all_specs + (_disk_watchdog_spec,)`.
- Missing test: `tests/unit/services/disk_watchdog/test_engine_job.py::test_disk_watchdog_boot_spec_concat_does_not_raise_type_error` — build the tuple via the real `compose_boot_specs(...)`, append the spec, assert no `TypeError` and that the spec ends up registered.

## 13. L10 — Moved-head delta (`0ec69addd` → `9b8ee2d7a`)

- Exactly 1 commit: `fix(disk-watchdog): single DISPATCHED alert, behavioural arming pin, claim/H6/M11 polish`; 12 files, +305/−94; core seam `daemon/api.py` only.
- Re-run at `9b8ee2d7a` (detached `dw-test-tip2`, imports proven): **162 passed / 162**, 22.32s, exit 0.
- Both defects survive the move: JobSpec `TypeError` **still present** (expression byte-identical); all 4 seals **still stale**, including the lane's own 2.
- **Arming/dispatch pin scope:** the new "behavioural arming pin" (`test_h7_behavioral_arming_failure_reports_once`) pins **arming-FAILURE reporting** (`up=0` + awaited report), NOT the arming default. `ENSEMBLE_DISK_WATCHDOG_ENABLED` unset → armed is pinned only by a source-string assertion (`test_arm_imports.py:108`). No test asserts "env unset → armed" / "env=0 → disabled", and **no test references queue-pause at all**. The incident class is therefore only partially pinned (NEW-1 pins single-DISPATCHED-alert with real telemetry, on a synthetic verdict + fake queue).

## 14. Coverage statement

- Covered: the disk-watchdog unit suite, the sources/guard set, the touched-area dual-side regression, the five destructive refusals, the mock/asynchrony realism, both DB drivers, and a live armed boot with all six requested observations.
- **Not covered:** the whole-tree Tier-2 leg (§6, pending/DEFERRED as reported); tree-wide effects outside the touched area; the live `/api/metrics` gauge exposition (auth blocked direct reads — `up` inferred); real concurrent-load behaviour of the evaluator/fences beyond unit-level; any leg against a lane head committed after `9b8ee2d7a`.
- **Explicitly skipped:** web/frontend automation — this feature has no UI.

## 15. Artifacts & hygiene

- Ad-hoc packs registered in `.agents/tester/PACKS.md` (§ registration block).
- Quarantine entry: `.agents/tester/QUARANTINE.md` (seal-map, deterministic pre-existing).
- **Written to `/home/nea/ensemble-src/.agents/tester/` (main checkout), NOT the lane worktree**, because the lane is under concurrent review and must stay pristine. The lane worktree was verified clean after an initial mis-scoped write was reverted; the lane owner should port these artifacts.

### 15.1 Scratch cleanup (disk-emergency compliant)

All five detached trees created by this campaign were removed (`git worktree remove --force`, each confirmed gone), plus the stray `probe_dw.py`:

| Path | du before | Result |
|---|---|---|
| `.ens-scratch/dw-test-tip` | 457 M | removed, rc 0 |
| `.ens-scratch/dw-test-base` | 429 M | removed, rc 0 |
| `.ens-scratch/dw-test-mut` | 440 M | removed, rc 0 |
| `.ens-scratch/dw-test-tip2` | 431 M | removed, rc 0 (1st attempt refused by the fleet RAM guard) |
| `.ens-scratch/dw-t2-tip` | 430 M | removed, rc 0 |
| `.ens-scratch/probe_dw.py` | 4 K | removed, rc 0 |

- `df -B1 --output=avail /`: **7,088,496,640 → 9,376,079,872** bytes = **+2,287,583,232 B (~2.13 GiB) recovered**; `df -h` 6.6 → 8.8 GiB avail.
- Worktree registry **147 → 142** (−5, exact match); `worktree list | grep -c 'dw-test\|dw-t2-tip'` = **0**.
- Protected paths all PRESENT afterwards: `/home/nea/ensemble-src`, `ensemble-src-wt-disk-watchdog`, `scripts-pin`, `stage-v3272`, `integrate-v0336`.
- Lane worktree `git status --porcelain` **empty** (never modified by this campaign).
- No worktree, clone or full-tree burst was created after the disk-critical directive; the whole-tree Tier-2 leg was not started (see §6.1) precisely so no further scratch would be needed.

---

## 16. ensure.md validation (Core, scoped)

Validated in the existing lane worktree per the disk directive (no new worktree). Pack run scrubbed **per-variable** (`env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD -u DATABASE_URL -u DATABASE_URL_POSTGRES`) — never `env -u POSTGRES_*`, which is a silent no-op in bash.

| Requirement (Core) | Validation | Result |
|---|---|---|
| Critical — no regressions in changed packs | `disk_watchdog_unit_test` + `sources_guard_unit_test` + Tier-1 dual-side | ✅ PASS (159/159, 82/82, NET-NEW 0) |
| Critical — deadlock / concurrency integrity | `env -u … timeout 300 bash test/packs/concurrency_atomic_unit_test.sh` | ✅ **PASS (quarantine-adjudicated)**: 94 passed / 5 failed / 74 skipped in 124.01s; all 5 reds are `test_instance_metadata_atomic.py` `DetachedInstanceError` nodes listed at `QUARANTINE.md:152` — **0 non-quarantined reds**. Verified against the registry, not taken on trust. |
| Critical — no sync DB calls on the asyncio event loop | same pack (thread-identity legs) | ✅ PASS (same run) |
| Critical — `dev.sh` carries `--timeout-graceful-shutdown 10` | static grep | ✅ PASS — `dev.sh:159` (comment at `:156`) |
| Important — all converted async callers awaited (`_get_system_prompt_tokens`, `_compute_context_usage`, `get_queue_stats`) | grep of every call site | ✅ PASS — 0 bare/unawaited calls (remaining hits are comments/docstrings) |
| Nice-to-have — no dead code from the fix | import check | not separately run (no deletions in the change set) |

Context: `asyncio.to_thread` occurrences in `daemon/` = 1691.

**Enforcement notice:** the registered PACKS.md invocation scrubs only two variables (`POSTGRES_DB`, `DATABASE_URL_POSTGRES`) and would leave the ambient `POSTGRES_HOST/PORT/USER/PASSWORD` in scope. The pack was therefore run with the full per-variable scrub. The PACKS.md row should be amended — a two-variable scrub is not a prod fence.

## 17. Head-tracking disclosure

The lane advanced **twice** while this campaign ran. Evidence is pinned exactly:

| Head | What was measured |
|---|---|
| `0ec69addd` | full campaign: L1/L2/L3/L5/L6/L7 + L4 audit |
| `9b8ee2d7a` | disk_watchdog suite re-run: **162/162**; JobSpec defect still present; 4 seals still stale; arming-pin scope analysed |
| `e0e8cf069` (current) | read-only plumbing only: **no commit after `9b8ee2d7a` touches the disk_watchdog package or its tests** (`grep -c disk_watchdog` = 0); JobSpec defect **still present** at `api.py:4541`; all 4 seals **still stale** |

The `0ec69addd → e0e8cf069` range also contains a full `origin/latest` merge (82 files, +55,397/−204), which is outside this feature's authorship and outside this verification.
