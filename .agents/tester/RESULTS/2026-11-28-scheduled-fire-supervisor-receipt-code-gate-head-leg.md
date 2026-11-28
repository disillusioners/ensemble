# Tester Code Gate — HEAD Leg: scheduled-fire supervisor receipt-truth fix

Date: 2026-11-28 (UTC)
Worktree: `/home/nea/ensemble-src-wt-sched-supervisor`
Branch: `fix/scheduled-fire-supervisor-receipt`
HEAD: `de0a07b1970ad7936c318bf112ff9c9cf2768601`
Mode: READ-ONLY code gate (no file modified, no commit, no push, no stage, no promote, no live/dev DB writes; hermetic SQLite only)
Tester instance: `32b33c28-9bcc-44d3-a91c-1b5a307ef327`

## Verdict

**FAIL (gate-hygiene, not behavior)** — every lane/delivery-path pack and pin suite is green and matches its base census (zero behavior regressions), but the adjacent repository/guard check `tests/unit/repositories/test_source_gc_repository.py` carries **3 BRANCH-INTRODUCED reds** (missing sanctioned-lane marker on the lane's own `daemon/manager.py` hunk) against a declared 1-red baseline. One further red in that file is pre-existing/upstream (frontend tree-level pin) and not attributable to this branch.

## Fence acknowledgement

Rule #1 (NO ENV-DUMP COMMANDS) acknowledged and enforced across every dispatched worker: no `env`, `printenv`, `set`, `export -p`, `declare -x`, or `env | grep` was run by any agent; non-secret knobs read only via `printf '%s\n' "${VAR:-}"`-style access; `.env` checked only by `stat` + `grep -q` (no values printed). Rule #2 (no `#` inside backslash continuation) and Rule #3 (`cd` first, `.venv/bin/python`, `ENSEMBLE_SELF_ENV=dev`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned, per-variable `env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT`) enforced on every command.

## 1. Provenance (worker `02d5aad9-c0cc-4afd-b045-b9805d36773d`)

```
$ git rev-parse HEAD
de0a07b1970ad7936c318bf112ff9c9cf2768601
$ git branch --show-current
fix/scheduled-fire-supervisor-receipt
$ git status --porcelain
 M .agents/approver/active.md
?? .agents/approver/active.md.displaced-20261127-rogue-containment-p2
?? .agents/approver/scheduled-fire-supervisor-receipt-tracking.md
```
(3 pre-existing `.agents/approver/` entries — untouched.)

```
$ .venv/bin/python -c "import sys, daemon, daemon.graph; print(sys.version); print(daemon.__file__); print(daemon.graph.__file__)"
3.14.7 (main, Aug 14 2026, 15:35:28) [Clang 22.1.3 ]
/home/nea/ensemble-src-wt-sched-supervisor/daemon/__init__.py
/home/nea/ensemble-src-wt-sched-supervisor/daemon/graph.py
```
PROVENANCE-SAFE: both `daemon` paths resolve inside the gated worktree.

```
$ stat -c '%a %n' .env ; grep -q 'ensemble_prod' .env && echo PROD_FOUND || echo DEV_OK ; grep -q 'POSTGRES_DB=ensemble_dev' .env && echo POSTGRES_DB_DEV_OK || echo POSTGRES_DB_NOT_DEV
600 .env
DEV_OK
POSTGRES_DB_DEV_OK
```

Final state re-verified after every leg: HEAD unchanged; `git status --porcelain` identical (3 pre-existing entries).

## 2. Supervisor & Receipt Packs (verbatim)

### `test/packs/por_b3_receipt_supervisor_unit_test.sh` (workers `5379f186…` first run 48/48 in 52.36s; verbatim re-run `9b7c08b2…`)
```
=== Test Pack: por_b3_receipt_supervisor_unit_test ===

--- slicing proof: --collect-only over the declared file set ---
SLICING PROOF: OK (48 nodes collected, expected 48)

--- lane b3: Addendum-A execution receipts + scheduled-fire supervisor ---
................................................                         [100%]
48 passed, 7 warnings in 54.42s
SUMMARY: 48 passed, 7 warnings in 54.42s
RESULT: PASS
PACK_EXIT=0
```
(warnings elided in this copy — 7 pre-existing deprecations: langchain_core Pydantic V1 on 3.14, SQLAlchemy sqlite datetime adapter; full capture `/tmp/por_b3_gate_verbatim.txt`.)

### `test/packs/por_b4_stale_running_sweep_unit_test.sh` (workers `43023acd…` first run 80/80 in 17.97s; verbatim re-run `c01d9a45…`)
```
=== Test Pack: por_b4_stale_running_sweep_unit_test ===

--- slicing proof: --collect-only over the declared file set ---
SLICING PROOF: OK (80 nodes collected, expected 80)

--- lane b4: Shape-B stale-running sweep + rider + supervisor riders ---
........................................................................ [ 90%]
........                                                                 [100%]
80 passed, 1 warning in 16.48s
SUMMARY: 80 passed, 1 warning in 16.48s
RESULT: PASS
PACK_EXIT=0
```
(`/tmp/por_b4_gate_verbatim.txt`, sha256 `2dd1eb6223a1e9d7099f3f1278a1f75c632eb9f601838668416896a1b4a8ef75`.)

## 3. Per-file test table (direct runs: `timeout 300 … -q -p no:randomly -p no:xdist --tb=short -rfs --color=no`)

| File | Collected | Passed | Skipped | Failed | Exit | Runtime | Base census | Verdict |
|---|---|---|---|---|---|---|---|---|
| `tests/unit/services/test_execution_receipt_pins.py` | 13 | 13 | 0 | 0 | 0 | 25.76s | 13n | MATCH |
| `tests/unit/services/test_scheduled_fire_supervisor_pins.py` | 35 | 35 | 0 | 0 | 0 | 31.02s | 35n | MATCH |
| `tests/unit/services/test_supervisor_riders_b4_pins.py` | 49 | 49 | 0 | 0 | 0 | 10.26s | 49n | MATCH |
| `tests/test_scheduler_adapter.py` | 96 | 96 | 0 | 0 | 0 | 12.50s | 96n, 0F/0S | MATCH |
| `tests/unit/services/test_schedule_phase1_guards.py` ⚠️ path corrected (brief said `tests/unit/test_schedule_phase1_guards.py`, which does not exist) | 21 | 21 | 0 | 0 | 0 | 2.68s | 21n, 0F/0S | MATCH |
| `tests/unit/test_maintenance_rearm.py` | 17 | 17 | 0 | 0 | 0 | 2.26s | 17n, 0F/0S | MATCH |
| `tests/unit/test_maintenance_seed_canonical.py` | 3 | 3 | 0 | 0 | 0 | 1.60s | 3n, 0F/0S | MATCH |
| `tests/unit/test_scheduler_deferred_delivery_pin.py` | 31 | 31 | 0 | 0 | 0 | 206.14s | 31n, 0F/0S | MATCH |
| `tests/unit/test_scheduler_deferred_mechanism_probe.py` | 15 | 15 | 0 | 0 | 0 | 105.34s | 15n, 0F/0S | MATCH |
| `tests/test_scheduler_api.py` | 87 | 87 | 0 | 0 | 0 | 8.96s | (no census given) | GREEN |
| `tests/unit/repositories/test_source_gc_repository.py` | 44 | 40 | 0 | **4** | **1** | 58.79s (re-run) | 44n, 1 pre-existing red | **FAIL — 3 net-new reds** |

Totals across the lane/delivery-path surface (excluding the gc file): **367 collected / 367 passed / 0 skipped / 0 failed**. Plus packs: 48 + 80 = 128 PASS.

### `TestReceiptTruthRealSubstrate` (worker `3c02d145…`, `-v -rA`): 26 collected / 26 passed / 0 skipped / 0 failed, exit 0, 4.50s

Node IDs (all PASSED) in `tests/unit/services/test_supervisor_riders_b4_pins.py::TestReceiptTruthRealSubstrate`:
`test_five_clause_receipt_truth` ← **the 5-clause smallest test**, `test_refused_redrive_does_not_increment_the_cap`, `test_healed_row_leaves_the_next_tick_candidate_set`, `test_landed_delivery_does_not_bump_the_redrive_budget`, `test_sixty_three_minute_live_delivery_is_not_terminalized`, `test_began_fire_with_no_jobitem_is_never_redriven`, `test_false_terminalized_row_with_handles_mints_no_second_delivery_real_substrate`, `test_legacy_queued_null_instance_rows_never_enter_the_redrive_path`, `test_terminalize_refuses_to_flip_an_executed_row`, `test_callback_closes_a_falsely_terminalized_row`, `test_heal_closes_a_falsely_terminalized_row`, `test_resurrection_guard_is_not_widened`, `test_claim_refuses_when_the_lineage_shows_a_delivery[job]`, `…[message]`, `…[task]`, `test_lineage_probe_has_no_time_floor`, `test_redrive_attempts_bounds_the_refusal_loop`, `test_marker_lands_on_a_failed_to_dispatch_row`, `test_the_re_drive_path_leaves_the_job_item_id_null`, `test_the_floor_direction`, `test_jobitem_creation_failure_shape_at_probe_and_claim`, `test_two_tick_end_to_end`, `test_the_re_drive_path_writer`, `test_legacy_queued_versus_the_widened_heal`, `test_malformed_json_metadata_never_raises_on_sqlite`, `test_redrive_attempts_atomic_bound`.

Also green under `-v -rA`: `test_scheduled_fire_supervisor_pins.py::TestReceiptTruthLane` 12/12.

Clause (e) non-vacuity (runtime-only perturbation, no repo mutation; `/tmp/gate_clause_e_nonvacuity.py`):
- A as-written → GREEN (`skipped_delivery_in_flight=1`, `terminal_dead_lineage=0`, `terminal_cap=0`, `terminalized=[]`).
- B JobItem evidence blinded → RED (`skipped_delivery_in_flight` 1→0, re-drive callback fires).
- C `FakeInstanceRepo({'inst-1':'terminated'})` → RED (`terminal_dead_lineage` 0→1, row → `failed-to-dispatch`).
Scope boundary: this proves the pin bites at HEAD; it is NOT a base-sha RED proof (would require mutation, forbidden by this read-only gate).

## 4. `py_compile` + Migration

- `py_compile` over the 9 touched `.py` files (`daemon/repositories/source/models.py`, `…/source/repository.py`, `…/task/repository.py`, `daemon/services/scheduled_fire_supervisor.py`, `daemon/sources/adapters/scheduler.py`, `daemon/manager.py`, `tests/unit/services/_supervisor_v5_fakes.py`, `…/test_scheduled_fire_supervisor_pins.py`, `…/test_supervisor_riders_b4_pins.py`): **EXIT=0**, no `__pycache__` writes.
- Migration `daemon/migrations/versions/20261127_000001_add_schedule_execution_redrive_columns.sql`: UP = `ALTER TABLE schedule_executions ADD COLUMN redrive_attempts INTEGER NOT NULL DEFAULT 0;` + `ALTER TABLE schedule_executions ADD COLUMN supervisor_terminalized_at VARCHAR;` — **zero `DROP TABLE`/`DROP COLUMN` tokens** (NO_DROP_TOKENS).
  - (a) Pre-migration SQLite (13 cols) → `run_pending_migrations()` → `['20261127_000001']` applied → 15 cols; second run → `[]` (idempotent); existing row data preserved (`redrive_attempts` backfilled 0, `supervisor_terminalized_at` NULL); raw re-apply of UP raises `duplicate column name` (runner is what makes it idempotent).
  - (b) Fresh `SQLModel.metadata.create_all()` → 15 cols already present; runner → `['20261127_000001']` without raising; second run → `[]`.
  - Temp SQLite files in `/tmp` only; Postgres vars scrubbed; no live/dev DB touched.
- `dev.sh` static guard (ensure.md Core): `--timeout-graceful-shutdown 10` present at `dev.sh:159`.

## 5. `test_source_gc_repository.py` — the 4 reds (worker `40e388e9…`, re-derived read-only; `/tmp/source_gc_gate_diag.txt`)

```
......................................FFF..F                             [100%]
4 failed, 40 passed, 1 warning in 58.79s
FAILED …::TestP11BootNoBehaviorChange::test_the_decision_lane_manager_drift_is_confined_to_decision_hunks
FAILED …::TestP11BootNoBehaviorChange::test_the_memoir_lane_manager_drift_is_confined_to_sanctioned_lane_hunks
FAILED …::TestP11BootNoBehaviorChange::test_the_group_chat_lane_manager_drift_is_confined_to_sanctioned_lane_hunks
FAILED …::TestP11BootNoBehaviorChange::test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level
PYTEST_EXIT=1
```
Note: the first run (`55ecab0f…`) reported the 4th red as `…_to_the_sanctioned_lane_hunks`; the re-derived run shows it is `…_at_the_tree_level` (the declared baseline node). The re-derived run is reproducible and structurally explained below; the first run's 4th-node label is treated as a reporting slip.

| Red | @base `84124b57a` | @HEAD | Attribution |
|---|---|---|---|
| decision / memoir / group-chat manager.py pins (`:1395`, `:1418`, `:1443`; one helper `_manager_hunks_missing_sanctioned_marker` over span `rev-list --first-parent --merges -1 HEAD` = `84124b57..HEAD`) | 0 offenders | **1 offender** | 🔴 **BRANCH-INTRODUCED** (commits `3535a7730`, `1cafcc2c2`) |
| frontend tree-level pin (`:1542`, fixed base `FRONTEND_UI_LANE_SANCTIONED_BASE=858a85e31` at `:901`) | 68 | 68 (identical diff text) | 🟡 **PRE-EXISTING / UPSTREAM** (introduced by `bd86f6aa7` 2026-11-19; red at `origin/latest` too) |

The offending `daemon/manager.py` hunk (the only hunk in `git diff 84124b57..HEAD -- daemon/manager.py`, 1 file / +5 −2):
```
-            # 20261127_000001_add_schedule_execution_redrive_attempts.sql.
-            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redrive_attempts INTEGER DEFAULT 0",
+            # 20261127_000001_add_schedule_execution_redrive_columns.sql.
+            # W6 — `redrive_attempts` is NOT NULL DEFAULT 0 on BOTH drivers
+            # (the SQLModel field is NOT NULL); a NULL counter would make the
+            # refusal-loop bound compare NULL and refuse every claim.
+            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redrive_attempts INTEGER NOT NULL DEFAULT 0",
```
It contains none of the 9 `SANCTIONED_LANE_MARKERS` tokens (`decision`, `memoir`, `group chat`, `compact-note`, `self-service-promote`, `checkpoint-retention-lane`, `boot-recovery`, `tool-usage`, `central maintenance`). The test file itself is UNCHANGED on the branch (`git diff --stat 84124b57..HEAD -- tests/unit/repositories/test_source_gc_repository.py` empty). The branch touched 14 files, none under `frontend/`.

Frontend red: the passing span variant (`:1478-1482`) diffs `84124b57..HEAD -- frontend/` (empty ⇒ vacuously clean by design); the failing tree-level variant diffs the fixed base and always sees the 68 upstream hunks across 15 foreign paths.

## 6. ensure.md status (scoped, Core)

- Critical: changed packs PASS (por_b3, por_b4) ✅; `dev.sh` graceful-shutdown flag ✅; `concurrency_atomic_unit_test` NOT run — `daemon/manager.py` is a Tier-2 core-seam path (ensure.md Gate Tiers), but this gate was commissioned as the scoped HEAD leg only; the concurrency pack and the whole-tree Tier-2 leg are **not covered** here (disclosed).
- No contradictions with ensure.md method in this run (all runs pack-scoped, dual-layer timeout, no `-x`).
- `por_b3`/`por_b4` PACKS.md rows: not present in this worktree's `.agents/tester/PACKS.md` under those names (grep `por_b[34]` → no matches) — the lane added the pack scripts but the registration grep found nothing; flag as a PACKS.md integrity discrepancy for the lane owner.

## 7. Gaps / unverified

- W2 PG runtime execution — accepted, disclosed residual under the no-DB-writes fence; no PG-marked tests run.
- `concurrency_atomic_unit_test` and the Tier-2 whole-tree dual-side leg NOT run (out of this commission's scope).
- Base-sha RED proof of clause (e) not performed (would require mutation; read-only gate).
- First-run 4th-red label discrepancy (above) resolved by the re-derived run.
- Operational: three workers wedged after a COMPLETED→revive `send_message` (status `running`, no activity 1h+); terminated and replaced; anomaly `2e40e868` filed.

## 8. Worker instances

`02d5aad9-c0cc-4afd-b045-b9805d36773d` (provenance/static/migration) · `5379f186-35b8-4b92-85cb-df9477e657ce` (por_b3 run 1) · `43023acd-8704-4d53-be5d-5808e73e39f4` (por_b4 run 1) · `3c02d145-349c-494a-9408-ec0e2d316129` (lane pins) · `55ecab0f-45e6-4310-9ac5-c2016c41ee0b` (sched/gc pins run 1) · `6f6a829f-fb5f-4c28-8be1-d93e0f348dd3` (deferred delivery) · `cb950e02-51e4-4bc4-a63d-85e72e4331a0` (deferred probe) · `9b7c08b2-4ad3-42d8-aa9e-b4ae9d6e9247` (por_b3 verbatim) · `c01d9a45-a8b1-4ca3-8568-1c93f1524e7f` (por_b4 verbatim) · `40e388e9-0b8a-464c-b3eb-081c474e5b82` (gc diagnostic).
