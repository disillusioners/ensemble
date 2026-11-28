# Post-Merge Verification Gate — scheduled-fire supervisor receipt-truth lane (merged tip `c8de86df5`)

Date: 2026-11-28 (UTC)
Worktree: `/home/nea/ensemble-src-wt-sched-supervisor`
Branch: `fix/scheduled-fire-supervisor-receipt`
HEAD: `c8de86df586677da6d3e48c54b9cfbbd7f3d65f7` = origin/latest `5cc5912f7` (v0.31.64 bump) + lane. Merge `8098d735ff` ("Merge remote-tracking branch 'origin/latest' (5cc5912f7) into fix/scheduled-fire-supervisor-receipt"): P1 `01c9a3f87` (lane pre-merge), P2 `5cc5912f7`; then `ac1c89972` (gate-artifact docs), `c8de86df5` (CHANGELOG v0.31.65). `git rev-list --count 5cc5912f7..HEAD` = 14.
Mode: READ + RUN ONLY — no file modified inside the worktree, no commit/push/stage/promote/tag, no live/dev DB writes, no PG-marked tests, no process killed.
Gate root (CONTEXT_KEY): `9a8d7f8d-4309-40f4-8bdb-0ce71cffeaa5`. Prior gate: `RESULTS/2026-11-28-scheduled-fire-supervisor-receipt-code-gate-head-leg.md` (HEAD `de0a07b19`).

## 0. VERDICT — **READY** for the `v0.31.65` stage (no blocking item) · 3 non-blocking residuals · 4 handoffs

Every commissioned leg (plus the 14:05Z addendum) executed to completion. No lane-introduced failure anywhere in the matrix.

| # | Leg | Result |
|---|---|---|
| 1 | Provenance | **PASS** — `daemon.__file__` / `daemon.graph.__file__` both inside the gated worktree; HEAD `c8de86df5…` / branch exact; `.env` mode 600, dev-only |
| 2 | Lane pin files (per file) | **PASS 97/97** (13 / 35 / 49 — census exact) |
| 3 | `por_b3` / `por_b4` packs | **PASS 48/48 · 80/80** — own `--collect-only` == declared == run; `SLICING PROOF: OK` on both |
| 4a | Tier-2 whole-tree dual-side | Sweep **42,226 nodes** (accounting closed); comparator **exit 1** at sweep level (127 head-only vs P2 / 124 vs P1) → §6 ladder + full-composition base proof: **118/127 RED at base under the identical shard composition**, 9 residual = 2 xdist-crash artifacts + 3 base-proven flakes + 4 single-sample dense reds (3/3 solo-green both legs) → **genuinely NET-NEW = EMPTY, both forms, both bases**. 90-min advisory **breached** (+27 min main leg; closing legs ~72 min incl. the wedge) — declared |
| 4b | `concurrency_atomic_unit_test` | **FAIL as-run (exit 1) 5F / 94P / 74S** — the 5 = QUARANTINE.md `:154` set exactly (same ids, lines, signature, counts); **0 non-quarantined failures**; base-proven **5/5 F at P1 and P2** → ensure.md Critical intent satisfied; pack cannot emit PASS until the 5 are deselected |
| 5 | Gate file `test_source_gc_repository.py` | **`1 failed, 43 passed`** — sole red = upstream FE tree-level pin (68 offenders, `bd86f6aa7`); the **3 P11 lane pins GREEN** at the merged tip |
| 6 | Scheduler / delivery surface | **PASS 221/221** (96 + 87 + 21 + 17) |
| 7 | Clause (e) non-vacuity | **Pin bites at the merged tip**: blinded JobItem evidence → RED `:975`; terminated instance → RED `:975/:976/:978/:979`; as-written GREEN |
| + | Addendum (14:05Z) | Positive control + sharpened negative were NOT covered by existing nodes → **2 TEST-ONLY files (3 nodes) PASS**; **8 runtime perturbations → 8 RED → 3 restore GREEN** |

**Non-blocking residuals (disclosed, not hidden):** (1) the Tier-2 9-id residual is composition/crash class, not lane-attributable — but 4 of those ids rest on a single dense sample per side (QUARANTINE.md pending follow-up: dense 3× per side of shards 01 + 06, ~17 min); (2) the Tier-2 budget breach; (3) the concurrency pack's as-run FAIL is quarantine-only (pack script hygiene).

**Handoffs to the leader:** (a) fold the two untracked addendum files into the lane — `tests/unit/services/test_receipt_truth_positive_control_pins.py`, `tests/unit/services/test_receipt_truth_between_turns_completed_pins.py` (test-only ⇒ Tier-0, no regression leg re-triggered) and register them (extend `por_b3` 48 → 51, or a new PACKS.md row); (b) fix the canon recipe §3 `#`-in-continuation env-dump trap (anomaly `5e7890a8`); (c) re-stamp the concurrency PACKS.md rows to `94P / 5F (QUARANTINE :154) / 74S` and make the pack script `--deselect` the 5 quarantined ids + emit `RESULT: FAIL` before a non-zero exit; (d) optional: dense 3× per side of shards 01 + 06 when the host is quiet.

ensure.md status (Core, scoped to the change set): Critical — changed packs PASS ✅ (por_b3, por_b4); deadlock/concurrency integrity — intent satisfied under quarantine-aware accounting ✅ (disclosed as-run FAIL); `dev.sh --timeout-graceful-shutdown 10` — carried from the prior gate (`dev.sh:159`); the lane's 22-file delta does not touch `dev.sh`. Tier-2 (Gate Tiers) — run ✅ (breach declared). No ensure.md method contradiction: every run was pack/shard-scoped under explicit timeouts, no `-x`, quarantine-aware.

## 1. Fence acknowledgement (Rule #1 — acknowledged and enforced)

No agent in this gate ran `env`, `printenv`, `set`, `export -p`, `declare -x`, `env | grep …`, or any environment-printing command. Non-secret knobs were read only via `printf '%s\n' "${VAR:-}"`; secret presence only via `${VAR:+SET}` (no value). Rule #2 (no `#` inside a backslash continuation) — every fence was a single line with no comments. Rule #3 — every command began with `cd /home/nea/ensemble-src-wt-sched-supervisor &&`; `.venv/bin/python` 3.14.7 only; `ENSEMBLE_SELF_ENV=dev` (unit legs) and `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` SET explicitly (never `env -u`'d); PG scrubbed per-variable (`-u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_URL -u DATABASE_URL`, plus `DATABASE_URL_POSTGRES` and the `PG*` family where the registered row names them) — never `env -u POSTGRES_*`; the `ENSEMBLE_AUTH_*` family unset whole (7 names). Rule #4 — no promote/stage/tag/push, no live/dev DB writes, no PG-marked tests; the only worktree write is this file.

Ambient shell facts that made the fence load-bearing (presence only, no values): `ENSEMBLE_SELF_ENV=live`, `OPENAI_BASE_URL` SET, `ENSEMBLE_AUTH_ISSUER` SET, `ENSEMBLE_AUTH_DISCOVERY_URL` SET, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES` SET, `POSTGRES_DB/HOST/USER` unset. Under the fence, `import daemon.config` leaves `POSTGRES_DB/POSTGRES_HOST/POSTGRES_USER/DATABASE_URL` absent from `os.environ` (boolean probe).

## 2. Provenance (item 1)

```
$ git rev-parse HEAD            → c8de86df586677da6d3e48c54b9cfbbd7f3d65f7
$ git branch --show-current     → fix/scheduled-fire-supervisor-receipt
$ git status --porcelain        → (empty, clean; pre-existing .agents/approver/ entries were committed in ac1c89972)
$ .venv/bin/python -c "import sys, daemon, daemon.graph; print(sys.version); print(daemon.__file__); print(daemon.graph.__file__)"
3.14.7 (main, Aug 14 2026, 15:35:28) [Clang 22.1.3]
/home/nea/ensemble-src-wt-sched-supervisor/daemon/__init__.py
/home/nea/ensemble-src-wt-sched-supervisor/daemon/graph.py
```
**PROVENANCE-SAFE** — both resolve INSIDE the gated worktree (never the canonical tree). `.env`: mode `600`, `DEV_OK` (no `ensemble_prod`), `POSTGRES_DB_DEV_OK`. Every leg re-asserted provenance in its own pre-flight; `git status --porcelain` was empty before and after every leg.

Merge topology / core-seam interplay surface:
- `8098d735ff^1` = `01c9a3f87af64d1258f611be5ebff5e748ea10b2` · `8098d735ff^2` = `5cc5912f706fda7cc2793973aaf8521aceec19d1`.
- Lane delta over latest on the three paths the commission named (`git diff --stat 5cc5912f7..HEAD`): **`daemon/manager.py | 9 +++++++++` only** (0 lines in `daemon/tools/instance.py`, `daemon/tools/filesystem.py`).
- What the merge itself brought in (`git diff --stat 8098d735ff^1..8098d735ff`): `daemon/manager.py 15 +-`, `daemon/tools/filesystem.py +425 −31`, `daemon/tools/instance.py +34`.

## 3. Per-file table (direct single-file runs; `timeout 300 … -q -p no:randomly -p no:xdist -p no:cacheprovider --tb=short -rfEs --color=no`)

| File | Collected | Passed | Skipped | Failed | Exit | Runtime (pytest / wall) | Expected | Verdict |
|---|---|---|---|---|---|---|---|---|
| `tests/unit/services/test_execution_receipt_pins.py` | 13 | 13 | 0 | 0 | 0 | 21.16s / 28s | 13 | MATCH |
| `tests/unit/services/test_scheduled_fire_supervisor_pins.py` | 35 | 35 | 0 | 0 | 0 | 28.58s / 34s | 35 | MATCH |
| `tests/unit/services/test_supervisor_riders_b4_pins.py` | 49 | 49 | 0 | 0 | 0 | 10.25s / 17s | 49 | MATCH |
| `tests/unit/repositories/test_source_gc_repository.py` | 44 | 43 | 0 | **1** | **1** | 46.55s / 52s | `1 failed, 43 passed` | MATCH (sole red = upstream FE baseline) |
| `tests/test_scheduler_adapter.py` | 96 | 96 | 0 | 0 | 0 | 11.95s / 18s | 96 | MATCH |
| `tests/test_scheduler_api.py` | 87 | 87 | 0 | 0 | 0 | 8.51s / 15s | 87 | MATCH |
| `tests/unit/services/test_schedule_phase1_guards.py` | 21 | 21 | 0 | 0 | 0 | 3.14s / 9s | 21 | MATCH |
| `tests/unit/test_maintenance_rearm.py` | 17 | 17 | 0 | 0 | 0 | 2.22s / 7s | 17 | MATCH |
| **Totals** | **362** | **361** | **0** | **1** | — | — | — | — |

Verbatim summary lines: `13 passed, 7 warnings in 21.16s` · `35 passed, 1 warning in 28.58s` · `49 passed, 1 warning in 10.25s` · `1 failed, 43 passed, 1 warning in 46.55s` · `96 passed, 10 warnings in 11.95s` · `87 passed, 1 warning in 8.51s` · `21 passed, 1 warning in 3.14s` · `17 passed, 1 warning in 2.22s`. All warnings are the pre-existing langchain_core Pydantic-V1-on-3.14 / SQLAlchemy sqlite-datetime deprecations.

**Verbatim FAILED set — the ONLY failure across all 8 files** (`grep -E '^(FAILED|ERROR) '`, 1 line):
```
FAILED tests/unit/repositories/test_source_gc_repository.py::TestP11BootNoBehaviorChange::test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level
```
No SKIPPED lines anywhere. The three P11 lane pins (`test_the_decision_lane_manager_drift_is_confined_to_decision_hunks`, `test_the_memoir_lane_manager_drift_is_confined_to_sanctioned_lane_hunks`, `test_the_group_chat_lane_manager_drift_is_confined_to_sanctioned_lane_hunks`) are collected (collect.txt :39/:40/:41) and **GREEN** — `grep -E '^FAILED .*(decision_lane|memoir_lane|group_chat_lane)'` → `NO_LANE_PIN_RED`. **The 3 P11 lane reds from the prior gate did NOT return** (`01c9a3f87` fix holds through the merge).

Frontend baseline red — assertion block verbatim (`--tb=short`):
```
tests/unit/repositories/test_source_gc_repository.py:1557: in test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level
    assert self._frontend_ui_offending_hunks(diff) == []
E   assert [('frontend/s...', ...]), ...] == []
E     Left contains 68 more items, first extra item: ('frontend/src/app/components/job-queue-indicator/job-queue-indicator.component.spec.ts', ["+import { ComponentFixture...e } from '../../services/mission.service';", "+import { ProjectService } from '../../services/project.service';", ...])
```
68 offenders — identical to the prior gate; pre-existing/upstream (`bd86f6aa7`, 2026-11-19; POK `p11-frontend-tree-pin-upstream-red`). Marker list confirmed: `SANCTIONED_LANE_MARKERS = (` at `:939`, token `"scheduled-fire-supervisor",` at `:1040`.

Run-file sha256: pins `f610f75c…a80579` / `b36dcd81…6a36bcc` / `ebca90fe…d04bb`; gc `00d043d0ef9e3c8c18b672fff9e7b80f23f1f3ca05812906099d3ef9f274d22c`; sched-a `33c8f9cc…245b12` / `4685f13a…30e42`; sched-b `9c9c3813…0b60e` / `8292fd77…b7dd2` (transcripts under `/tmp/gate-pins/`, `/tmp/gate-gc/`, `/tmp/gate-sched-a/`, `/tmp/gate-sched-b/`).

## 4. Packs (item 3) — re-derived with their OWN `--collect-only`; counts declared BEFORE running

Declared from `git show HEAD:.agents/tester/PACKS.md`: row `:329` `por_b3_receipt_supervisor_unit_test` = `tests/unit/services/test_execution_receipt_pins.py` (13) + `tests/unit/services/test_scheduled_fire_supervisor_pins.py` (35) = **48**; row `:330` `por_b4_stale_running_sweep_unit_test` = `tests/unit/services/test_stale_running_sweep_pins.py` (20) + `tests/unit/services/test_stale_running_sweep_rider_pins.py` (11) + `tests/unit/services/test_supervisor_riders_b4_pins.py` (49) = **80**.

### `test/packs/por_b3_receipt_supervisor_unit_test.sh` — own `--collect-only`: `48 tests collected in 0.89s`, `grep -c '::'` = 48, COLLECT_EXIT=0, 0 collection errors. Declared = collected = run: **48 / 48 / 48**.
```
=== Test Pack: por_b3_receipt_supervisor_unit_test ===

--- slicing proof: --collect-only over the declared file set ---
SLICING PROOF: OK (48 nodes collected, expected 48)

--- lane b3: Addendum-A execution receipts + scheduled-fire supervisor ---
................................................                         [100%]
48 passed, 7 warnings in 42.90s
SUMMARY: 48 passed, 7 warnings in 42.90s
RESULT: PASS
```
(warnings summary elided — the 7 pre-existing deprecations.) PACK_EXIT=0 · WALL_S=56 · sha256 `/tmp/gate-porb3/run.txt` = `f723a018197a0f263d65bfc8064295eba3a2566c12fddff9f632e36ad65881dc`.

### `test/packs/por_b4_stale_running_sweep_unit_test.sh` — own `--collect-only`: `80 tests collected in 0.60s`, `grep -c '::'` = 80, COLLECT_EXIT=0, 0 collection errors. Declared = collected = run: **80 / 80 / 80**.
```
=== Test Pack: por_b4_stale_running_sweep_unit_test ===

--- slicing proof: --collect-only over the declared file set ---
SLICING PROOF: OK (80 nodes collected, expected 80)

--- lane b4: Shape-B stale-running sweep + rider + supervisor riders ---
........................................................................ [ 90%]
........                                                                 [100%]
80 passed, 1 warning in 16.36s
SUMMARY: 80 passed, 1 warning in 16.36s
RESULT: PASS
```
PACK_EXIT=0 · WALL_S=30 · sha256 `/tmp/gate-porb4/run.txt` = `26b2c27857dc4930d176321a1597c5e932de9730d199e4759a0f09da47aee4b2`.

Pack total: **128 / 128 PASS** (matches PACKS.md `:329`/`:330`). Dual-layer timeout on both (outer `timeout 300` + the scripts' internal timers, neither touched).

## 5. Clause-(e) non-vacuity at the merged tip (item 7) — runtime-only, no repo mutation

Pin: `tests/unit/services/test_supervisor_riders_b4_pins.py::TestReceiptTruthRealSubstrate::test_five_clause_receipt_truth`. As-written, single node under the fence: **1 passed, exit 0, 0.86s**.

| Variant | Verdict | skipped_delivery_in_flight | terminal_dead_lineage | terminal_cap | terminalized | redrive cb | row.status |
|---|---|---|---|---|---|---|---|
| A as-written (JobItem admission=active + inst completed) | **GREEN** | 1 | 0 | 0 | [] | 0 | dispatched |
| B JobItem evidence blinded (no job seed) | **RED** | 0 (1→0) | 0 | 0 | [] | 1 | dispatched |
| C no evidence + instance `terminated` | **RED** | 0 | 1 (0→1) | 0 | `[('exec-C','dead_lineage: instance inst-1 is terminated',False)]` | 0 | failed-to-dispatch |

Verbatim first-failing assertion: B → `tests/unit/services/test_supervisor_riders_b4_pins.py:975: assert out_e.skipped_delivery_in_flight == 1, out_e`. C → `:975` (first), plus `:976` (`terminal_dead_lineage == 0`, was 1), `:978` (`rec_e.terminalized == []`, non-empty), `:979` (`status == "dispatched"`, was `"failed-to-dispatch"`); `:977` (`terminal_cap == 0`) passes.

**Both perturbations go RED — the pin bites at the merged tip** (the merge's `daemon/tools/instance.py` / `filesystem.py` changes did not sever the blinded JobItem read or the instance-bearing assertions). Harness `/tmp/gate_clause_e_nonvacuity.py`, sha256 `4061db3a7c817d72fd7b7baa3052199250264863873e29d20af5c5d96c804604` (in-memory SQLite StaticPool, imports the test module from the gated worktree, sets `ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR=1`, monkeypatches nothing on disk). Pre/post porcelain: empty/empty. Source archived in Appendix A.

## 6. `concurrency_atomic_unit_test` (item 4b) — **FAIL as-run (exit 1): 5 failed / 94 passed / 74 skipped** — all 5 reds = the QUARANTINE.md `:154` set (exact match, pre-existing); **0 non-quarantined failures**

Registered invocation (PACKS.md canonical rows ~`:2615/:2632/:2651`): `env -u POSTGRES_DB -u DATABASE_URL_POSTGRES timeout 300 bash test/packs/concurrency_atomic_unit_test.sh` (run with the full fence of §1 added). Declared baseline `99 passed / 0 failed / 74 skipped` (13-file set). The pack script clears addopts (`--override-ini="addopts="`); the 74 skips are runtime skip guards — no PG marker exists in any of the 13 files (grep census) — so no PG-marked test ran and no DB was written.

Own `--collect-only`: **173 collected**, RC 0, 0 collection errors (13 files present). Run: **173 = 94 P + 5 F + 74 S**. Diff vs declared baseline: −5 P / +5 F / 0 S.

Verbatim pack output (`/tmp/gate-conc/run.txt`, sha256 `911558770997097d336cafc0f1f19eef1a474fba4cca582400b0927104dc2ffb`):
```
=== Test Pack: concurrency_atomic_unit_test ===
[note] Running 13 test file(s):
  - tests/test_deadlock_fix.py
  - tests/test_cascade_race3.py
  - tests/test_cascade_concurrency.py
  - tests/test_cascade_unified.py
  - tests/test_observer_race1.py
  - tests/test_observer_correlation.py
  - tests/test_observer_late_msg.py
  - tests/test_instance_metadata_atomic.py
  - tests/test_project_repository_atomic.py
  - tests/test_gate_threading_serialization.py
  - tests/test_finalize_job_h15.py
  - tests/test_cascade_integration.py
  - tests/test_report_lane_phase2.py
..........ssssssssssssssssssssssssssssssssssssssssssssssssssssssssssFFF. [ 41%]
..FF...................................................ssssssssssssssss. [ 83%]
.............................                                            [100%]
=========================== short test summary info ============================
FAILED tests/test_instance_metadata_atomic.py::TestSetMetadataFunctional::test_set_first_key
FAILED tests/test_instance_metadata_atomic.py::TestSetMetadataFunctional::test_set_overwrites_existing_key
FAILED tests/test_instance_metadata_atomic.py::TestSetMetadataFunctional::test_set_preserves_sibling_keys
FAILED tests/test_instance_metadata_atomic.py::TestUpdateTitleFunctional::test_update_title_for_existing_instance
FAILED tests/test_instance_metadata_atomic.py::TestUpdateTitleFunctional::test_update_title_overwrites_previous
5 failed, 94 passed, 74 skipped, 58 warnings in 123.69s (0:02:03)
```
(5 × `sqlalchemy.orm.exc.DetachedInstanceError` tracebacks elided; the pack script — `set -euo pipefail` — exited bare with code 1 and emitted NO `RESULT:` line, a documented quirk.) PACK_EXIT=1 · WALL_S=130 (pytest 123.69 s; under the 280 s script timer and the 300 s outer cap — no timeout). Load isolation: one other pytest process was present pre-launch; the worker waited it out (20 s) and ran with **no overlap** (disclosed). Pre/post porcelain: empty/empty.

**Tester adjudication (on evidence, not on the worker's word):** QUARANTINE.md row `:154` (read directly) names `tests/test_instance_metadata_atomic.py` ×5 — the SAME five node ids at the SAME line numbers (`:67`, `:74`, `:82`, `:128`, `:134`), same pack, quarantined 2026-11-10 as "deterministic pre-existing, NOT flaky", red at base `f49006b92` via a read-only A/B leg with identical FAILED list and identical exception signature (`DetachedInstanceError: Instance <Instance …> is not bound to a Session`), as-run `5F/94P/74S`, **re-confirmed 2026-11-17** at `e387d2297` (two runs, identical FAILED sets). Today's node set and counts are identical to that row. Under ensure.md ("Quarantine-aware: tests in QUARANTINE.md are skipped and do not fail a requirement"), the Core Critical items "Deadlock / concurrency integrity" and "No sync DB calls on the asyncio event loop" have **0 non-quarantined failures** (94/94 non-quarantined nodes pass; `test_deadlock_fix.py`, the cascade races, the observer race and the thread-identity tests are all in the passing set). The pack is NOT marked PASS (as-run exit 1). Base-proof of these 5 ids relative to THIS merge (P1 `01c9a3f87` / P2 `5cc5912f7`) is carried by the Tier-2 leg in §7.

Improvement notices (test-side, not applied — read + run gate):
- PACKS.md's "canonical" rows (~`:2615/:2632/:2651`) still declare `99P/0F/74S`; stale since 2026-11-10 — re-stamp as `94P / 5F (QUARANTINE :154) / 74S`.
- The pack script should `--deselect` the 5 quarantined node ids (so the pack can emit `RESULT: PASS` under quarantine-aware accounting) and emit `RESULT: FAIL` + a summary line before exiting non-zero (test-pack explicit-output contract).

## 7. Tier-2 whole-tree dual-side leg (item 4a) — comparator exit 1 at sweep level (composition artefacts) → after the recipe §6 ladder + full-composition base proof: **genuinely NET-NEW = EMPTY, both forms, both bases** · 90-min advisory **BREACHED (+27 min — declared, one re-scope)** · closing leg for the 84 non-shard_04 ids: §7.9

Worker `fed7d584-ee96-4cac-b557-ba790eb2e61f`. Canon recipes read in full (deterministic paths): `ensure.md` 73 lines · `whole-tree-base-proven-diff.md` 144 (+ `sweep_digest_verdict.sh` 192) · `failed-digest-equality-gate.md` 117 · `ab-base-leg-provisioning-artifacts.md` 63 · precedent `RESULTS/2026-11-10-memoir-v2-gate.md` 281. Recipe §3's defective fence block was NOT copied (comment-free one-line SWEEP FENCE used, byte-identical on all three legs; recorded divergence: `ENSEMBLE_SELF_ENV` UNSET per recipe form, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` SET). Evidence kept under `/tmp/gate-tier2/` (32 MB).

### 7.1 Provenance — 3 legs, all asserted
| Leg | Tree | `daemon.__file__` / `daemon.graph.__file__` | Interpreter |
|---|---|---|---|
| HEAD | `/home/nea/ensemble-src-wt-sched-supervisor` @ `c8de86df586677da6d3e48c54b9cfbbd7f3d65f7` (merge `8098d735ff` is an ancestor) | both inside the gated worktree | `.venv` py 3.14.7 · pytest 9.0.2 · xdist 3.8.0 |
| BASE P2 (primary) | `/tmp/gate-tier2/base-p2` @ `5cc5912f706fda7cc2793973aaf8521aceec19d1` (v0.31.64 bump = release baseline) | `IDENTITY True` → `/tmp/gate-tier2/base-p2/daemon/{__init__,graph}.py`; worker cwd verified; post-run re-check OK | shared venv python + `PYTHONPATH=/tmp/gate-tier2/base-p2` (PYTHONPATH wins over the editable `.pth`; `uv sync` not needed) |
| BASE P1 (attribution) | `/tmp/gate-tier2/base-p1` @ `01c9a3f87af64d1258f611be5ebff5e748ea10b2` (lane pre-merge) | `IDENTITY True` → `/tmp/gate-tier2/base-p1/daemon/…` | same |

Boolean PG probe at HEAD under the fence: `{'POSTGRES_DB': False, 'POSTGRES_HOST': False, 'POSTGRES_USER': False, 'DATABASE_URL': False, 'ENSEMBLE_SELF_ENV': False}`. `pgrep pytest` empty at start; 16 cores, ~7 GB RAM available. `install-audit.jsonl` preserved (sha `c1b7fdc2…`) and **unchanged** afterwards (no restore needed).

### 7.2 Collection, sweep set, exclusions
HEAD: **`42238/43519 tests collected (1281 deselected) in 141.85s`**, COLLECT_EXIT=0, **0 collection errors**, 1,831 files (587 ids contain spaces — `mapfile` preserved them). Sweep set **42,226 = 42,238 − 12**. Exclusions (registry) with compensating pins: `tests/performance/test_message_api_cost.py` (12 nodes; pin `regression_performance`) · `tests/packs/*` via `--ignore` (g7 sys.exit trap; pin: registered pack scripts) · `tests/e2e/test_context_injection_hybrid.py` via `--ignore` (import-time `:8079` GET; pin `e2e_workflows_ensure_test`) · live-`:8079` e2e cells: **0 members** in the collected set (pin `e2e_workflows_ensure_test`, Release Gate). DF-4 serial shard: 7 files / 78 nodes (`dual_backend_engine|auth_pg_scratch_helper|scratch_pg`). Base legs collected only the head-red files: P2 `6298/6306 (8 deselected)`, P1 `6298/6306 (8 deselected)`, RC=0, 0 errors; **0 head-red ids ABSENT at either base**.

### 7.3 Projection and budget (fail-loud)
Shard-0 probe (3,243 nodes, `-n auto`=16): 360 s → 540 nodes/min. Pre-re-scope projection ≈120–135 min → **breach survived the shard-0 re-projection → STOP + ONE re-scope**: v1 13 shards → v2 shard_00 + 8 LPT file-boundary shards (~4,863 nodes / 212–215 files each); `-n` left at auto (raising it rejected on memory evidence — an OOM could hit a foreign lane). v2 measured 182–280 s/shard. **Actual total ≈ 117 min vs 90 min advisory → BREACH (+27 min)**: head sweep 43.4 min (52.5 min incl. collection/sharding), base legs 18 min, ladder + full-composition proof ~40 min.

### 7.4 HEAD sweep — shard table (`/tmp/gate-tier2/head/progress.final.tsv`, from each shard's own summary line)
```
shard|nodes|P|F|E|S|xfail|dur_s|rc
shard_00|3243|3181|45|0|17|0|360|1
shard_01|4864|4733|83|0|48|0|219|1
shard_02|4863|4795|30|0|38|0|223|1
shard_03|4863|4763|45|0|55|0|192|1
shard_04|4863|4733|96|1|28|5|241|1
shard_05|4863|4806|34|4|19|0|262|1
shard_06|4863|4766|80|0|16|1|280|1
shard_07|4863|4772|64|17|10|0|191|1
shard_08|4863|4707|72|0|84|0|182|1
shard_serial|78|77|0|0|1|0|21|0     (no -n)
TOTAL|42226|41333|549|22|316|6|2171|
```
Total head shard wall 2,171 s (36.2 min). No sweep shard died (all had summary lines → no bisection). **9 xdist worker crashes** (each node reported FAILED, worker restarted): shard_02 gw1/gw10/gw8 (`test_compaction_escape_hatches_round2.py` ×3 over-budget tiktoken tests); shard_03 gw10 `test_post_restart_arm_notify_drill_smoke.py::test_drill_smoke` (QUARANTINE xdist-flaky row), `test_message_metadata_send_message_revive.py::…::test_send_message_on_running_instance_does_not_fire_revive_branch`, gw6 `test_compaction.py::…::test_apply_ceiling_rule_matches_reference[12]`; shard_05 gw2 `test_message_metadata_retry_recovery.py::…::test_read_revive_read_preserves_shared_prefix`; shard_06 gw0 `tests/property/test_turn_state_machine.py::…::test_state_machine`; shard_07 gw9 `test_compaction_never_blocked.py::…::test_phase2_p1_anti_refire_test_renamed_pattern_still_passes`. Two ladder group-serial runs died at the 30 s pytest-timeout killer (`test_compaction[12]`, named by the traceback) → isolated per node instead.

### 7.5 Red digests + comparator verdicts (vacuous check passes — none equals `e3b0c442…`, all > 0)
| Set | GREP-FULL (`^(FAILED|ERROR)` raw lines) | BARE-ID |
|---|---|---|
| HEAD | **580** (571 ids + 9 daemon LOG lines) `227b22db…806cc` | **571** `73a1507a…86960a` |
| BASE P2 (571 re-run → 422 F + 22 E + 127 P) | **453** (444 + 9) `00c9ffd8…dda92` | **444** `2ebc6744…3dcdd` |
| BASE P1 (571 re-run → 425 F + 22 E + 124 P) | **456** (447 + 9) `e6a77ae6…d6795` | **447** `e409ab61…7c203` |

Per-head-red accounting at base: P2 PASS 127 / FAILED 422 / ERROR 22 / SKIPPED 0 / ABSENT 0 / TIMEOUT 0 = 571; P1 124 / 425 / 22 / 0 / 0 / 0 = 571.

`sweep_digest_verdict.sh` — **P2, raw GREP-FULL inputs → EXIT 1** (verbatim):
```
--- FORM=grepfull ---
  BASE unique ids: 453   HEAD unique ids: 580
  base-only (FIXED at head): 2
  head-only (NET-NEW reds):  129
  in BOTH sets:               451
  DIGEST base: 00c9ffd8ee498619f3de61f5858dc688d994d73d326c3eb515a75381c16dda92
  DIGEST head: 227b22dbed5e88ab7407f2f55a201ebd2cd07632a0aefa8de302357e24c806cc
  VERDICT [FORM=grepfull]: NET-NEW = 129 (NOT EMPTY — the sets differ)
--- FORM=bareid ---
  BASE unique ids: 444   HEAD unique ids: 571
  base-only (FIXED at head): 2
  head-only (NET-NEW reds):  129
  in BOTH sets:               442
  DIGEST base: c4a1a3df2a964e5b5ca956b456a836645edbb6a9b9ba89f8a610cd7f30299b13
  DIGEST head: 7294b547fc3ce1d8bf91f632f315239788f2db38ceb1a785f2510054102d72ac
  VERDICT [FORM=bareid]: NET-NEW = 129 (NOT EMPTY — the sets differ)
=== FINAL VERDICT ===
NET-NEW is NOT EMPTY in at least one form — the whole-tree leg's net-new claim does NOT hold as stated.
```
**P2, suffix-stripped BARE-ID (v1.0.3) → EXIT 1:** both forms `BASE 444 / HEAD 571 · base-only 0 · head-only 127 · both 444 · DIGEST base 2ebc6744…3dcdd · DIGEST head 73a1507a…86960a · VERDICT [grepfull]: NET-NEW = 127 · VERDICT [bareid]: NET-NEW = 127`. **P1, raw GREP-FULL → EXIT 1:** `456/580 · base-only 2 / head-only 126 / both 454 · DIGEST base e6a77ae6…d6795 · head 227b22db…806cc · NET-NEW = 126` (both forms). **P1, stripped BARE-ID → EXIT 1:** `447/571 · 0 / 124 / 447 · DIGEST base e409ab61…7c203 · head 73a1507a…960a · NET-NEW = 124`. Raw `LC_ALL=C comm` BARE-ID: P2 **127/0/444**, P1 **124/0/447**; GREP-FULL: P2 129/2/451, P1 126/2/454 (the raw-form ±2 are two `tests/test_api.py` nodes with differing message suffixes — the v1.0.3 trap; the stripped form collapses them). Full id lists: `/tmp/gate-tier2/verdict-*/sweep_digest_verdict.log`, `head_only.{p1,p2,union}.bare.txt`, `head_only.{p1,p2}.verbatim.txt`.

Head-only union P2∪P1 = **129 ids** (P2-only 5, P1-only 2). By file: `test_defer_blocked_api.py` 22 · `test_slash_commands_router.py` 21 · `test_injection_api.py` 19 · `test_instance_search_api.py` 13 · `test_initiative_message_integration.py` 10 · `test_work_router.py` 7 · `test_mcp_warmup_pool.py` 6 · `test_hide_kb_instances.py` 5 · `test_critical_notes_phase2_orchestrator.py` 4 · `test_instance_list_order_api.py` 3 · `test_prompt_reload_tool.py` 3 · singles elsewhere. HEAD-sweep signature for the API/router bulk: `daemon/services/db_offload.py:188: RuntimeError: Task <Task pending name='starlette…call_next…coro'> got Future attached to a different loop`. The lane's delta on top of P2 touches 7 `daemon/` files (manager.py +9, one migration, source models/repository, task repository, scheduled_fire_supervisor, scheduler adapter) — **none** of db_offload/loader/api.py/graph.py/instance_messaging/task_processor/job_queue_service.

### 7.6 Classification ladder + full-composition base proof → adjudication
Ladder (one pytest process per node, 3× per side): **HEAD alone ×3 over the 128 non-killer ids → 126 PASS 3/3**, 1 P/P/F (`test_chart_tools_reuse_integration.py::…::test_third_call_revives_revived_charter_unchanged` — QUARANTINE composition-flake row; P/P/P at P2, F/P/P at P1 — flakes on both legs), 1 F/F/F (`tests/tools/test_proc_secret_env.py::TestProcZeroChange::test_no_overlay_byte_identical_to_p1` — **F/F/F at P2 AND P1 as well**; passes only inside a populated session → pre-existing/session-state-sensitive on every leg), 1 TIMEOUT/PASSED/TIMEOUT (`test_compaction.py::…::test_apply_ceiling_rule_matches_reference[12]` — T/P/T at P2, P/P/T at P1 → pre-existing timing-sensitivity at the 30 s pytest-timeout on every leg). **Full-composition proof** (base P2, identical `shard_04` ids = 4,863 nodes, identical runner/fence): 99F/3E/4728P/28S/5xf in 265 s; **42 of the 43 sweep head-only ids from shard_04 are RED at base under the SAME composition** (only the chart-tools flake is not); head-only 1 / base-only 6 / both 96 — and all 4,863 shard_04 ids exist at base (no lane-added test in that shard, so the reproduction is pure composition, not lane pollution).
→ The 126 "PASS alone / RED in sweep" ids are **order/session-state/load-sensitive under dense xdist composition and present identically at base**. **NET-NEW (genuinely new) = EMPTY in both forms on both bases.** Lane-side vs merge-side: P1 has 3 fewer head-only than P2; the differences are the `test_api.py` suffix pair plus flaky/composition-class members on both sides.

### 7.7 The 5 QUARANTINE.md `:154` nodes — status per leg (closes §6)
`tests/test_instance_metadata_atomic.py::TestSetMetadataFunctional::{test_set_first_key, test_set_overwrites_existing_key, test_set_preserves_sibling_keys}` · `::TestUpdateTitleFunctional::{test_update_title_for_existing_instance, test_update_title_overwrites_previous}` → **5/5 FAILED at HEAD · 5/5 FAILED at P2 · 5/5 FAILED at P1** (in the "both" set; not net-new) → **pre-existing relative to THIS merge**, consistent with the quarantine row.

### 7.8 Accounting closure, cleanup, post-state
Head: 41,333 P + 549 F + 22 E + 316 S + 6 xfailed = **42,226 == sweep set**; + 12 excluded = **42,238 == collected** (0 individually-resolved nodes). Base: 571 → P2 422+22+127 = 571; P1 425+22+124 = 571. Head-red unique 571 = 549 F + 22 E. Base-leg provisioning artifacts: #1 (checkout-family name) did not fire; #2 (`.venv/bin/python` relative to base root) appeared only as base-only reds in the full-composition re-run (`test_sync_runner.py::TestPinningTestReferentialIntegrity` ×2 — kept out of any "fixed" column); #3 nested-pytest cache writes (below). Worktrees: `worktree remove --force` rc=0 ×2, `worktree prune` rc=0, `gate-tier2` entries = **0**; base trees had 0 tracked dirt. Gated worktree final: `git rev-parse HEAD` = **`c8de86df5…`**; `git status --porcelain` **byte-identical to baseline** (only the pre-existing untracked tester RESULTS file — this report); `install-audit.jsonl` unchanged.

Worker disclosures: (a) one launch wrote `env PYTHONPATH=… -u …` (assignment before the options) → `env` treated `-u` as the command, **nothing ran**, relaunched correctly; (b) two `/bin/sh` bashism errors (`${PIPESTATUS[0]}`, `<(…)`) aborted their own command lines before execution — re-run POSIX; (c) one tool-call race launched a runner before `write_file` landed (exit 127, nothing ran); (d) `.pytest_cache/v/cache/{lastfailed,nodeids}` (gitignored, pre-existing dir) touched by **nested** pytest invocations inside tests — every direct invocation used `-p no:cacheprovider`; (e) worker-filed anomaly `a2bc40e8`: `proc_run`'s cap counts exited rows and `proc_stop` cannot free them.

### 7.9 Closing leg — full-composition base proof for the 84 non-shard_04 head-only ids
> The §7.6 proof reproduces the dense-composition reds at base for shard_04's 43 ids. The remaining 84 head-only ids (other shards) were, at the end of the main leg, classified by (i) 3/3 solo-pass at HEAD, (ii) pass at base in the sparse base re-run, (iii) the shared `db_offload.py:188` loop-affinity signature, (iv) zero lane reach into the failing subsystem. The tester judged that insufficient as *inference* for a core-seam promote gate and dispatched a closing leg: identical-composition (full shard) re-run at base P2 for every other shard that contributed head-only ids.

**Execution record.** Closing-leg attempt 1 (same worker `fed7d584…`, revived with its manifests/runner): worktree recreated, identity `True`; shards 00–02 completed at base P2 under identical composition — **shard_00 `45 failed, 3181 passed, 17 skipped`** (head had 45F), **shard_01 `85 failed, 4731 passed, 48 skipped`** (head 83F; 1 head-only id GREEN at base: `tests/unit/tools/test_schema_registry.py::test_all…`, HEAD-solo 3/3 PASS), **shard_02 `33 failed, 4791 passed, 39 skipped`** (head 30F; 2 head-only → 2 RED) — then the worker **WEDGED** (status RUNNING, zero activity 06:23Z → 14:20Z, ~8 h; transcript frozen at 176 messages; anomaly `e2f4757c`; the two earlier watchdog notices for this instance were false positives — anomaly `e09a4c5f`). Terminated by the tester at 14:20Z. **Attempt 2 (the one permitted re-dispatch) — replacement worker `14bdbc08-7589-4a90-a039-e47117a4b379`, resume from artifacts (27 m 12 s of measurement work):**

Inventory finding: on disk **all 8 non-04 shards were already complete** from attempt 1 (the driver ran 06:06:21→06:47:00Z and wrote `CLOSING_SUMMARY.txt` at 06:50Z — only the worker's *turn* wedged afterwards). Every shard output was verified before reuse: pytest summary line present, `.rc` present, **P+F+E+S+xf == nodes_run for every shard**; red sets re-derived in canon BARE-ID form (`grep -E '^(FAILED|ERROR) '` + prefix/suffix strip + `LC_ALL=C sort -u`) → node-id content identical to attempt 1's `red.txt` for all 8 shards (0 prev-only lines); `classify.tsv` byte-identical. Runner `run_shard.sh` read in full: `timeout 1750`, `-n auto`, `-p no:cacheprovider -q --tb=line -rEf`, `mapfile` form, no `#` inside any continuation → compliant. Base worktree recreated (attempt 1 had removed it): HEAD `5cc5912f7…`, porcelain 0; identity via `PYTHONPATH` pin → `/tmp/gate-tier2/base-p2/daemon/…` (negative control without `PYTHONPATH` resolves to the gated HEAD tree — the editable `.pth`; the pin is load-bearing). Leftover processes: 0; nothing killed. No dense shard needed re-running.

Reconciliation: the brief's "127 − 43 = 84" used attempt 1's `head_only.from_shard04.txt`, which is the **P1∪P2 union form** (41 P2 ids + 2 P1-only ids, both RED at base in full composition). The correct P2 split is **41 + 86 = 127** (independent recount 127; unattributed 0).

| shard | nodes_run | head-only N | RED@base | GREEN@base | wall_s | base P2 summary (identical runner) |
|---|---|---|---|---|---|---|
| shard_00 | 3243 | 4 | 4 | 0 | 409 | 45 failed, 3181 passed, 17 skipped in 396.99s |
| shard_01 | 4864 | 29 | 28 | 1 | 235 | 85 failed, 4731 passed, 48 skipped in 222.50s |
| shard_02 | 4863 | 2 | 2 | 0 | 215 | 33 failed, 4791 passed, 39 skipped in 203.40s |
| shard_03 | 4834 | 2 | 1 | 1 | 196 | 45 failed, 4693 passed, 96 skipped in 185.51s *(29 lane-added ids absent at base)* |
| shard_04 | 4863 | 41 | 40 | 1 | 265 | 99 failed, 4728 passed, 28 skipped, 5 xfailed, 3 errors in 252.94s *(main-leg proof)* |
| shard_05 | 4848 | 1 | 0 | 1 | 269 | 39 failed, 4772 passed, 33 skipped, 4 errors in 254.57s *(15 lane-added ids absent)* |
| shard_06 | 4863 | 25 | 20 | 5 | 274 | 82 failed, 4764 passed, 16 skipped, 1 xfailed in 260.06s |
| shard_07 | 4863 | 4 | 4 | 0 | 204 | 65 failed, 4771 passed, 10 skipped, 17 errors in 190.63s |
| shard_08 | 4863 | 19 | 19 | 0 | 226 | 72 failed, 4707 passed, 84 skipped in 216.53s |
| **TOTAL** | — | **127** | **118** | **9** | — | 118 + 9 = 127 ✔ |

(shards 03/05 ran the HEAD ids minus 29/15 lane-added ids that do not exist at base — files `test_supervisor_riders_b4_pins.py` / `test_scheduled_fire_supervisor_pins.py`; none of those 44 ids is in the HEAD red set, so the exclusion cannot affect the classification. Head-shard vs base-shard red counts track closely: 45↔45, 83↔85, 30↔33, 45↔45, 96↔99, 34↔39, 80↔82, 64↔65, 72↔72.)

**The 9 GREEN-at-base ids — fresh 3× solo at base P2 (one process per node) + HEAD solo 3× (`node_iso_head/matrix.tsv`, verified against per-run logs; fresh HEAD 5× for the two base-flaky ids):**
| # | id | base solo | HEAD solo | lane reach (test file) | class |
|---|---|---|---|---|---|
| 1 | `tests/unit/tools/test_schema_registry.py::test_all_three_bind_sites_derive_the_payload_once` | P/P/P | P/P/P | untouched; direct NONE | composition-sensitive, base-asymmetric (dense RED ×1 at HEAD only) |
| 2 | `tests/integration/test_message_metadata_send_message_revive.py::TestSendMessageRevive::test_send_message_on_running_instance_does_not_fire_revive_branch` | P/P/P | P/P/P | untouched; direct NONE | **xdist worker-crash artifact** (shard_03 gw3→gw2 died on it → controller-reported FAILED) |
| 3 | `tests/test_chart_tools_reuse_integration.py::TestT1RealDispatchReviveWalk::test_third_call_revives_revived_charter_unchanged` | P/P/P | P/P/**F** (`node_iso_head/n016_r3.txt`) | untouched | flaky both sides (QUARANTINE composition-flake row) |
| 4 | `tests/integration/test_message_metadata_retry_recovery.py::TestReadReviveRead::test_read_revive_read_preserves_shared_prefix` | P/P/P | P/P/P | untouched; direct NONE | **xdist worker-crash artifact** (shard_05 gw2 died on it) |
| 5 | `tests/message_queue_redesign/test_atomic_dequeue.py::TestDequeueAtomicClaim::test_dequeue_with_instance_filter_under_concurrency` | P/F/P + 5× F/P/P/P/P → **2/8 F** | P/P/P + 5× P/P/F/P/P → 1/5 F | untouched | flaky both sides (`assert 1 == 2` at `:413`, concurrency race) → **QUARANTINE.md new row** |
| 6 | `tests/unit/test_compaction_empty_guard_fallback.py::TestCompactionEmptySummaryTruncationFallback::test_none_content_summary_falls_back_to_truncation` | F/F/P under host contention + 5× P light load → **2/8 F** | P/P/P + 5× P | untouched; `daemon/compaction.py` NOT lane-changed | load-sensitive pre-existing flake (`assert 'timeout' == 'error'` at `:376`, `compaction.py:4290 budget deadline hit`) → **QUARANTINE.md new row** |
| 7–9 | `tests/unit/test_hide_kb_instances.py::TestListInstancesExcludeKB::{test_list_instances_exclude_kb_false, …_false_with_project_id, …_true_explicit}` | P/P/P ×3 | P/P/P ×3 | untouched; direct NONE | composition-sensitive, base-asymmetric (same file 2/5 RED at base in the identical dense shard) |

Lane production delta (7 files): `daemon/manager.py` +9 · `daemon/migrations/versions/20261127_000001_add_schedule_execution_redrive_columns.sql` +47 · `daemon/repositories/source/models.py` +11 · `daemon/repositories/source/repository.py` +641/−83 · `daemon/repositories/task/repository.py` +63 · `daemon/services/scheduled_fire_supervisor.py` +359/−134 · `daemon/sources/adapters/scheduler.py` +11 (lane total 22 files, +4850/−295). All 9 test files are untouched by the lane with ZERO direct (level-1) lane-changed imports; every one reaches lane-changed code only transitively (d=2…8 via manager.py / source models / task repo) — universal in this tree, hence not discriminating. (Correction over attempt 1's "2 files ZERO reach": that was a 1-level BFS; the full AST import-closure BFS finds transitive reach for all 9 — depth difference, not direction difference.)

**Closing-leg adjudication:** of 127 head-only ids, **118 reproduce RED at base P2 under the identical full-shard composition**; of the 9 residual, 2 are xdist worker-crash artifacts, 2 are proven both-side flakes, 1 is a base-reproducible load flake, and 4 are single-sample dense reds that are 3/3 green in isolation on both legs (3 of them in a file that is itself 2/5 red at base under the same shard). **None is lane-attributable on the evidence; genuinely NET-NEW = EMPTY stands.** Disclosed limit: the 4 base-asymmetric ids have one dense sample per side (not the ladder's 3×-at-dense-granularity); the optional closing step is a dense 3× per side of shards 01 + 06 (~17 min) when the host is quiet — registered as QUARANTINE.md pending follow-up, not run here (budget doctrine: the one re-scope is spent).

Attempt-2 disclosures: (a) fence application for the REUSED dense runs is attested by attempt 1's scripts/notes and the compliant `run_shard.sh`, not independently re-executable; every run attempt 2 executed itself used the fence verbatim; (b) attempt 2's own replication of shard_06 was **host-killed** at ~37 % (`[gw1] node down: Not properly terminated`, process group vanished, no rc) while another lane (`husk-recovery`) ran pytest concurrently (load 2.3–5.7) — discarded, shard_06 stands on the verified reused run; (c) per-run logs for 4 ids overwritten by a tag reuse — verdicts survive in `solo_base/matrix.tsv`; (d) cleanup: both worktrees removed (rc 0 ×2), pruned, `gate-tier2*` entries 0; gated worktree final `git rev-parse HEAD` = `c8de86df5…`, porcelain = 3 untracked lines byte-identical to baseline (RESULTS file + the two addendum test files); `install-audit.jsonl` unchanged; process census `pytest` 0 / `gate-tier2` 0. Evidence bundle: `/tmp/gate-tier2/resume/` (`RESUME_SUMMARY.txt`, `closing_leg_table.tsv`, `solo_base/matrix.tsv`, `solo_head/matrix.tsv`, `lane_reach.txt`, per-shard re-derived red/classify files).

## Positive control + sharpened negative (addendum — front-door directive 2026-11-28T14:05Z)

Worker `a198218e-320d-47e5-a80e-337ef668bb85` (high tier). Analysis first; TEST-ONLY additions only for the halves no existing node asserts. Fence rules (1)–(3) honored; `pgrep pytest` = 0 before every run (no overlap with the closing leg); `git rev-parse HEAD` unchanged (`c8de86df5…`); `git diff --stat` EMPTY (zero existing files modified).

### Phase A — existing-node analysis (every cited node run once: PASS)
| Case | Node | Verdict | What is missing (decisive) | Run |
|---|---|---|---|---|
| (1) | `test_supervisor_riders_b4_pins.py::TestReceiptTruthRealSubstrate::test_sixty_three_minute_live_delivery_is_not_terminalized` | PARTIAL | `FakeInstanceRepo({"inst-1": "completed"})` — not `running`; no turn-end callback; no `executed`/`completed_at` assertion; no second sweep | 1 passed |
| (1) | `…::TestReceiptTruthRealSubstrate::test_five_clause_receipt_truth` (clause (e)) | PARTIAL | instance `completed`, not `running`; never closes via callback; no `completed_at` | 1 passed |
| (1) | `test_scheduled_fire_supervisor_pins.py::test_slow_start_task_processing_not_redriven` | PARTIAL | fake repo only; no real row, no callback, no receipt assertion | 1 passed |
| (1) | `…::TestReceiptTruthLane::*` (12 nodes; representative `test_dead_lineage_ignores_the_reusable_completed_status`) | NOT COVERED | zero nodes seed `running` or test callback `completed_at` | 1 passed |
| (1) | `test_execution_receipt_pins.py::test_receipt_completed_fire_executed_with_handles` / `::test_closing_callback_closes_executed` / `::test_rearm_claim_pin_next_fire_turn_and_receipt` | PARTIAL | callback/repo tested alone — no supervisor sweep, no `running` instance, `completed_at is not None` only | 1 passed each |
| (2) | `…::TestReceiptTruthRealSubstrate::test_began_fire_with_no_jobitem_is_never_redriven` | PARTIAL | seeds `status="failed-to-dispatch"`, `instance_id=None`, 10 m old, `instance_repo=None` — not open `dispatched` + 63 m + instance `completed`; single tick | 1 passed |
| (2) | `…::test_false_terminalized_row_with_handles_mints_no_second_delivery_real_substrate` | PARTIAL | starts `failed-to-dispatch`, single tick | 1 passed |
| (2) | `…::TestNit1DeliveryEvidenceGate::test_instance_bearing_rows_skip_the_gate` | PARTIAL | `FakeInstanceRepo()` empty; single tick; no `!= failed-to-dispatch` / `redrive_attempts` check | 1 passed |
| (2) | `…::test_legacy_queued_null_instance_rows_never_enter_the_redrive_path` / `::test_resurrection_guard_is_not_widened` / `::test_heal_closes_a_falsely_terminalized_row` / `::test_callback_closes_a_falsely_terminalized_row` / `::test_redrive_attempts_bounds_the_refusal_loop` | NOT COVERED | legacy `queued`+`instance_id=None` selection; repo-method-only pins; `never-started` + refusing callback — none is `dispatched` + instance `completed` | 1 passed each |

**Conclusion:** neither case was asserted as a whole at HEAD → both added.

### Production seam's intended disposition for `completed` + open `dispatched` (quoted, `daemon/services/scheduled_fire_supervisor.py`)
`:80–86` — `_DEAD_INSTANCE_STATUSES = ("terminated", "error", "failed")` with `'completed'` DELIBERATELY ABSENT ("the REUSABLE between-turns status … an instance sitting at 'completed' says NOTHING about whether its fire delivered. Its presence here is what terminalized a legitimate 63-minute fire as 'failed-to-dispatch'"); `:660–668` — "Liveness is a property of the FIRE'S OWN delivery lineage, never of the session instance's status … The 180 s deadline is a SELECTION enqueue-grace ONLY — never a verdict timer"; `:690–709` — `LANDED`/`DEAD` → `_heal_landed_receipt` (close to the truth, return unconditionally, never re-driven); `BEGAN` → `skipped_delivery_began += 1`, "Neither re-drive nor terminalize".

### Phase B — files added (TEST-ONLY; untracked; NOT committed — a commit would move the gated tip)
| File | Nodes | Collected / Passed / Exit | Pytest / wall |
|---|---|---|---|
| `tests/unit/services/test_receipt_truth_positive_control_pins.py` — `TestReceiptTruthPositiveControl::test_running_instance_closes_truthfully_via_callback_with_completed_at` | 1 | 1 / **1** / 0 | 0.72 s / 5 s |
| `tests/unit/services/test_receipt_truth_between_turns_completed_pins.py` — `TestBetweenTurnsCompletedRealSubstrate::test_between_turns_completed_instance_done_jobitem_heals_and_never_redrives` (2A) · `::test_between_turns_completed_instance_absent_jobitem_began_stays_dispatched_across_ticks` (2B) | 2 | 2 / **2** / 0 | 0.90 s / 6 s |

Re-run after adding (clean co-import, nothing else touched): `test_supervisor_riders_b4_pins.py` **49 passed**; `test_scheduled_fire_supervisor_pins.py` **35 passed**.

What the new nodes assert (real substrate, frozen clock, in-memory SQLite):
- **(1) positive control** — 63-min `dispatched` row + live `JobItem(admission=active)` + instance **`running`** → `sweep_once`: `skipped_delivery_in_flight=1`, `terminal_dead_lineage=0`, `terminal_cap=0`, `terminalized=[]`, `claimed=[]`, no re-drive callback, row still `dispatched`, `completed_at` None → turn-end callback (`make_execution_receipt_callback`) at frozen `turn_end = t0+42 s` → row `executed`, `outcome=completed`, **`completed_at == turn_end`** (≠ triggered_at) → second sweep at `t0+305 s`: `candidates=0`, no terminalization, no re-drive, `completed_at` unchanged. (Reproduces the live shape of `ea4069af` / `489afa02` at HEAD.)
- **(2A)** — 63-min `dispatched` row + instance **`completed`** + `JobItem(admission=done, terminal_reason=completed)` → tick 1: `healed_receipt=1`, row **`executed`** (`!= failed-to-dispatch`), no callback, `terminalized=[]`, `redrive_attempts=0`; 3 more ticks at +305 s each (past the 180 s deadline + cap=2): `candidates=0`, `calls=[]`, `redrive_attempts=0`, still `executed`.
- **(2B)** — 63-min `dispatched` row + instance **`completed`** + JobItem **absent** + `MessageQueue(status=completed)` → tick 1: `skipped_delivery_began=1`, row **stays `dispatched`** (`!= failed-to-dispatch`), `calls=[]`, `terminalized=[]`, `redrive_attempts=0`; 3 more ticks at +305 s each: the row is re-**selected** every tick (`candidates=1`, `skipped_delivery_began=1`) but never re-**claimed** (`claimed=[]`, `calls=[]`, `redrive_attempts=0`, `redrive_count=0`), still `dispatched`. *Selection ≠ claim: the open BEGAN row is re-evaluated and skipped truthfully each 300 s tick — never re-claimed, never re-driven, never stamped `failed-to-dispatch`.*

### Non-vacuity — runtime perturbation, in-process, zero repo edits (harness `/tmp/gate-posneg/nonvacuity_harness.py`, sha256 `f5812bafb88c05fd926a24100a28f780e1eaa351638690a8ad3edb95e6bd77ea`; source in Appendix B)
| Node | Perturbation | RED (verbatim) | Restore |
|---|---|---|---|
| (1) | `resolve_execution_delivery` → `NO_DELIVERY` | `test_receipt_truth_positive_control_pins.py:119 … assert 0 == 1  +  where 0 = SupervisorResult(...).skipped_delivery_in_flight` | 1 passed |
| (1) | `record_execution_terminal_by_job` clears `completed_at` | `:145 … assert None is not None  +  where None = ScheduleExecution(..., status='executed', completed_at=None, ...).completed_at` | 1 passed |
| (2A) | `_resolve_verdict` → `NO_DELIVERY` + `_instance_status` → `"terminated"` | `test_receipt_truth_between_turns_completed_pins.py:129 … assert 0 == 1  +  where 0 = SupervisorResult(..., terminal_dead_lineage=1, ...).healed_receipt` | 1 passed |
| (2A) | `heal_execution_receipt_executed` stamps `failed-to-dispatch` | `:139 … assert 'failed-to-dispatch' != 'failed-to-dispatch'` | 1 passed |
| (2A) | `sweep_once` forces re-open + `redrive_attempts+1` + `_redrive` from tick 2 | `:149 … assert 1 == 0  +  where 1 = SupervisorResult(...).candidates` | 1 passed |
| (2B) | `_resolve_verdict` → `NO_DELIVERY` + `_instance_status` → `"terminated"` | `:212 … assert 0 == 1  +  where 0 = SupervisorResult(...).skipped_delivery_began` | 1 passed |
| (2B) | `resolve_execution_delivery` stamps `failed-to-dispatch` | `:222 … assert 'failed-to-dispatch' != 'failed-to-dispatch'` | 1 passed |
| (2B) | `_resolve_verdict` drops MQ evidence → `NO_DELIVERY` from tick 2 | `:232 … assert 0 == 1  +  where 0 = SupervisorResult(..., redriven=1, ...).skipped_delivery_began` | 1 passed |

**8 perturbations → 8 RED → 3 restore GREEN.** Post-state: `git status --porcelain` = only the two new untracked test files + this RESULTS file.

**Verdict for the addendum:** both cases are now asserted on the real substrate with multi-tick coverage and proven non-vacuous. The positive control holds at HEAD (running fire → `executed` + `completed_at` = turn end, no terminalization, no re-drive). The sharpened negative holds at HEAD (instance `completed` between turns + open row → `LANDED` heals to `executed`, `BEGAN` stays `dispatched` — never `failed-to-dispatch`, never re-driven across 4 ticks). **Handoff to the leader:** the two files are untracked/uncommitted by design (no ref move inside the gate) — fold them into the lane as a test-only commit (Tier-0 under ensure.md: no regression leg re-triggered) and register them (e.g. extend `por_b3`'s declared set 48 → 51, or add a PACKS.md row).

## 8. Notices

- 🔴 **Canon-recipe hazard (anomaly `5e7890a8`):** `.agents/tester/skills/whole-tree-base-proven-diff/whole-tree-base-proven-diff.md` §3 (`:48–54`) carries a `#` comment INSIDE the backslash-continued `env -u … \` fence (`:53`). Copied verbatim, bash joins `:53` into the logical line and the `#` comments out everything after it → the command collapses to a **bare `env`** (whole-environment print — live credentials) and `:54` runs as `-u: command not found`; pytest never runs. Same class as the 2026-11-25 incident. Workers were given a comment-free one-line fence; the file was NOT edited (read + run gate). **Needs a canon fix** (move the comment above the block / single-line form).
- **Fence divergence (recorded, intentional):** unit legs SET `ENSEMBLE_SELF_ENV=dev` (commission form; parity with the prior gate's census). The Tier-2 leg uses the recipe's `ENSEMBLE_SELF_ENV` UNSET form (see §7) so the heterogeneous whole-tree sweep cannot resolve the dev `.env`'s PG DSN — this serves commission fence #4 better than the literal `dev` pin; both legs identical.
- **PACKS.md rows:** `por_b3`/`por_b4` confirmed present at `:329`/`:330` by direct read and by `git show HEAD:… | grep`. The earlier "no matches" was a tool false-negative (the `grep_files` tool silently returns "No matches found" on this ~6,000-line file) — use `git show HEAD:… | grep` or direct line reads for PACKS.md.
- **Worker side actions (not gate work):** new skill `post-merge-verification-gate` (`8661b913-776d-4345-aca5-959674d59e60`, created by the por_b3 worker); POK entry `source-gc-03-merged-span-both-lanes-green` (`86051870-59e6-4133-be15-9104e07b00b2`); `skill_feedback` recorded on `test-pack-execution` (8/10 ×3).
- **Budget (Tier-2):** main leg ≈ 117 min vs the 90-min advisory (+27, one re-scope 13 → 9 LPT shards, fail-loud); closing legs ≈ 72 min more including the wedged attempt (driver 41 min + resume 27 min). Total Tier-2 wall ≈ 190 min. Structural for this corpus (42k nodes, 540 nodes/min measured) under the identical-command-shape contract; the ladder alone is ~40 min.
- **Worker lifecycle incidents:** Tier-2 worker `fed7d584…` genuinely wedged after its driver finished (RUNNING, zero activity 06:23Z → 14:20Z; anomaly `e2f4757c`) — terminated, ONE replacement (`14bdbc08…`) resumed from the verified on-disk artifacts (no dense shard re-run needed). The two earlier watchdog "stuck 1h56m" notices for that instance were false positives (anomaly `e09a4c5f` — `last_activity_at` never advanced during the long turn). The replacement's own shard_06 replication was host-killed at ~37 % while the `husk-recovery` lane ran pytest concurrently (load 2.3–5.7) — discarded; the reused run stands, re-verified by independent re-derivation.
- **Tooling:** `grep_files` silently returns "No matches found" on the ~6,000-line PACKS.md (anomaly `459416f2`) — the root cause of the prior gate's PACKS.md false negative; use `git show HEAD:… | grep` or direct line reads.
- **Quarantine ledger (count rose by 3 — a quality signal to surface):** added rows for `test_atomic_dequeue.py::…::test_dequeue_with_instance_filter_under_concurrency` (both-side concurrency-race flake, 2/8 F at base), `test_compaction_empty_guard_fallback.py::…::test_none_content_summary_falls_back_to_truncation` (load-sensitive, 2/8 F at base), and a consolidated 6-node whole-tree/xdist load-composition + worker-crash residual set (4 base-asymmetric single-sample ids + 2 xdist-crash artifacts; dense 3× per side pending). Active quarantined nodes touched by this gate that are NOT new: the `:154` concurrency set (5, re-proven 5/5 F at P1/P2), the chart_tools composition flake, the `test_post_restart_arm_notify_drill_smoke` xdist-flaky row.
- **Skill-store gap reported by the resume worker:** a mandated `injection-screen` skill does not exist in this project's skill store (its anomaly `ef1957fa`); the fence was applied manually.

## 9. Worker instances

`254ef7e1-3da0-49ca-a596-242bf5c21044` (provenance/PACKS.md/census) · `2dd0517c-8fce-493c-b836-68f8e3e52052` (por_b3) · `5be29ff5-7eec-41a1-b5d2-3275e75d1302` (por_b4) · `a1479a66-6bff-48e6-870b-07101bdf6a98` (lane pins per-file) · `496e48b4-fa78-459d-998a-2e5110b71a3e` (P11 gate file) · `5c223ada-231b-4f9c-9058-25086695ee7e` (scheduler adapter+api) · `da1a0c80-60ca-4b47-96cd-acc9c2cd4fe5` (scheduler guards+rearm) · `654780d1-8562-4ba1-90fc-b3ef534fa508` (clause (e)) · `549ee982-f7af-44d0-b9af-dbe66de6c607` (concurrency pack) · `fed7d584-ee96-4cac-b557-ba790eb2e61f` (Tier-2 whole-tree leg + closing-leg attempt 1 — wedged 06:23Z, terminated 14:20Z) · `14bdbc08-7589-4a90-a039-e47117a4b379` (Tier-2 closing leg, attempt 2 — resume from artifacts) · `a198218e-320d-47e5-a80e-337ef668bb85` (addendum: positive control + sharpened negative).

## Appendix A — clause-(e) harness (verbatim, sha256 `4061db3a…04604`)

```python
import asyncio, importlib.util, os, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path("/home/nea/ensemble-src-wt-sched-supervisor")
sys.path.insert(0, str(REPO))
os.environ["ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR"] = "1"

spec = importlib.util.spec_from_file_location(
    "b4pins", REPO / "tests/unit/services/test_supervisor_riders_b4_pins.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
import daemon.services.scheduled_fire_supervisor as sup

T = mod.TestReceiptTruthRealSubstrate


def fresh():
    eng = create_engine("sqlite:///:memory:",
                        connect_args={"check_same_thread": False},
                        poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    return eng, mod.SQLModelSourceRepository(eng)


async def scenario(seed_job, inst_statuses):
    eng, repo = fresh()
    old = (datetime.now(timezone.utc) - timedelta(minutes=63)).isoformat()
    T._seed_execution(repo, "exec-C", status="dispatched", instance_id="inst-1",
                      triggered_at=old, schedule_id="sched-e")
    if seed_job:
        T._seed_job(eng, "job-C", "exec-C", admission="active", instance_id="inst-1")
    rec = T._Recording(repo)
    calls = []

    async def cb(candidate):
        calls.append(candidate)
        return {"status": "redriven", "instance_id": "inst-new"}

    out = await T._supervisor(
        rec, cb,
        instance_repo=mod.FakeInstanceRepo(inst_statuses),
        task_repo=mod.FakeTaskRepo(),
    ).sweep_once()
    row = repo.get_latest_execution("sched-e")
    return out, rec, calls, row


def report(name, out, rec, calls, row, expect_green):
    checks = {
        "skipped_delivery_in_flight==1": out.skipped_delivery_in_flight == 1,
        "terminal_dead_lineage==0": out.terminal_dead_lineage == 0,
        "terminal_cap==0": out.terminal_cap == 0,
        "terminalized==[]": rec.terminalized == [],
        "row.status=='dispatched'": getattr(row, "status", None) == "dispatched",
    }
    green = all(checks.values())
    verdict = "GREEN (test passes)" if green else "RED (test would FAIL)"
    print(f"--- {name} ---")
    print(f"  skipped_delivery_in_flight = {out.skipped_delivery_in_flight}")
    print(f"  terminal_dead_lineage      = {out.terminal_dead_lineage}")
    print(f"  terminal_cap               = {out.terminal_cap}")
    print(f"  terminalized calls         = {rec.terminalized}")
    print(f"  redrive callback calls     = {len(calls)}")
    print(f"  row.status                 = {getattr(row, 'status', None)}")
    for k, v in checks.items():
        print(f"    assert {k}: {'OK' if v else 'FAIL'}")
    print(f"  => {verdict}  (expected {expect_green})")
    print()


async def main():
    await asyncio.gather()
    print("=== CLAUSE (e) NON-VACUITY PROBE (runtime-only; no repo file modified) ===\n")

    a = await scenario(seed_job=True, inst_statuses={"inst-1": "completed"})
    report("A. AS-WRITTEN clause (e): JobItem(admission=active) live + FakeInstanceRepo('completed')",
           *a, expect_green="GREEN")

    b = await scenario(seed_job=False, inst_statuses={"inst-1": "completed"})
    report("B. JobItem EVIDENCE BLINDED (no live delivery evidence) -> the pin must go RED",
           *b, expect_green="RED")

    c = await scenario(seed_job=False, inst_statuses={"inst-1": "terminated"})
    report("C. No delivery evidence + instance DEAD ('terminated') -> the instance-bearing assertions must go RED",
           *c, expect_green="RED")


asyncio.run(main())
```

## Appendix B — addendum non-vacuity harness (verbatim, `/tmp/gate-posneg/nonvacuity_harness.py`, sha256 `f5812bafb88c05fd926a24100a28f780e1eaa351638690a8ad3edb95e6bd77ea`)

```python
"""In-process runtime perturbation non-vacuity harness for Phase B3.

Runs each new test node as-written (baseline GREEN), under each
discriminating runtime monkeypatch (RED, printing verbatim pytest
assertion lines), and after full restoration (restored GREEN).
Zero repository source files are modified.
"""

from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlmodel import Session

REPO = Path("/home/nea/ensemble-src-wt-sched-supervisor")
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from daemon.repositories.source.models import ExecutionStatus, ScheduleExecution  # noqa: E402
from daemon.repositories.source.repository import (  # noqa: E402
    DeliveryVerdict,
    LineageVerdict,
    SQLModelSourceRepository,
)
from daemon.services import scheduled_fire_supervisor as sup  # noqa: E402

NODE_1 = (
    "tests/unit/services/test_receipt_truth_positive_control_pins.py"
    "::TestReceiptTruthPositiveControl"
    "::test_running_instance_closes_truthfully_via_callback_with_completed_at"
)
NODE_2A = (
    "tests/unit/services/test_receipt_truth_between_turns_completed_pins.py"
    "::TestBetweenTurnsCompletedRealSubstrate"
    "::test_between_turns_completed_instance_done_jobitem_heals_and_never_redrives"
)
NODE_2B = (
    "tests/unit/services/test_receipt_truth_between_turns_completed_pins.py"
    "::TestBetweenTurnsCompletedRealSubstrate"
    "::test_between_turns_completed_instance_absent_jobitem_began_stays_dispatched_across_ticks"
)

PYTEST_FLAGS = [
    "-q",
    "-p", "no:randomly",
    "-p", "no:xdist",
    "-p", "no:cacheprovider",
    "--tb=short",
    "--color=no",
]


def _run_node(node: str) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = int(pytest.main([*PYTEST_FLAGS, str(REPO / node)]))
    return rc, buf.getvalue()


def _extract_failure_lines(output: str) -> list[str]:
    return [
        line
        for line in output.splitlines()
        if line.startswith(("E   ", "FAILED ", "tests/unit/services/"))
    ]


@contextlib.contextmanager
def _patch_attr(obj: object, name: str, replacement: object):
    orig = getattr(obj, name)
    setattr(obj, name, replacement)
    try:
        yield orig
    finally:
        setattr(obj, name, orig)


def _run_case(label: str, node: str, expected_rc: int) -> None:
    rc, out = _run_node(node)
    status = "PASS" if rc == 0 else "FAIL"
    ok = rc == expected_rc
    print(f"[{label}] exit={rc} ({status}) expected_exit={expected_rc} -> {'OK' if ok else 'UNEXPECTED'}")
    if rc != 0:
        for line in _extract_failure_lines(out):
            print(f"  {line}")
    else:
        summary = [ln for ln in out.splitlines() if "passed" in ln]
        if summary:
            print(f"  {summary[-1]}")
    if not ok:
        raise AssertionError(f"{label}: expected exit={expected_rc}, got {rc}\n{out}")


def main() -> None:
    print("=== PHASE B3 NON-VACUITY HARNESS (in-process, zero repo edits) ===")

    # ── Case (1): Positive control ────────────────────────────────────────
    _run_case("1.BASELINE", NODE_1, expected_rc=0)

    def _no_delivery(self, execution_id, job_item_id=None, *, lookback_cutoff=None):
        return DeliveryVerdict(LineageVerdict.NO_DELIVERY)

    with _patch_attr(SQLModelSourceRepository, "resolve_execution_delivery", _no_delivery):
        _run_case("1.PERTURB_NO_EVIDENCE", NODE_1, expected_rc=1)

    orig_term_by_job = SQLModelSourceRepository.record_execution_terminal_by_job

    def _clear_completed_at(self, job_item_id, outcome, error_message=None):
        row = orig_term_by_job(self, job_item_id, outcome, error_message)
        with Session(self.engine) as session:
            session.exec(
                text(
                    "UPDATE schedule_executions SET completed_at = NULL "
                    "WHERE job_item_id = :jid"
                ).bindparams(jid=job_item_id)
            )
            session.commit()
        return self.get_latest_execution(row.schedule_id) if row is not None else None

    with _patch_attr(SQLModelSourceRepository, "record_execution_terminal_by_job", _clear_completed_at):
        _run_case("1.PERTURB_COMPLETED_AT_NONE", NODE_1, expected_rc=1)

    _run_case("1.RESTORE", NODE_1, expected_rc=0)

    # ── Case (2A): Between-turns completed + done JobItem ─────────────────
    _run_case("2A.BASELINE", NODE_2A, expected_rc=0)

    async def _no_delivery_verdict(self, candidate, lookback_cutoff, result):
        return DeliveryVerdict(LineageVerdict.NO_DELIVERY)

    with (
        _patch_attr(sup.ScheduledFireSupervisor, "_resolve_verdict", _no_delivery_verdict),
        _patch_attr(sup.ScheduledFireSupervisor, "_instance_status", lambda self, iid: "terminated"),
    ):
        _run_case("2A.PERTURB_INSTANCE_TERMINATED", NODE_2A, expected_rc=1)

    orig_heal = SQLModelSourceRepository.heal_execution_receipt_executed

    def _heal_stamps_ftd(self, execution_id, outcome, instance_id=None):
        orig_heal(self, execution_id, outcome, instance_id)
        with Session(self.engine) as session:
            row = session.get(ScheduleExecution, execution_id)
            if row is not None:
                row.status = ExecutionStatus.FAILED_TO_DISPATCH.value
                session.add(row)
                session.commit()
                session.refresh(row)
            return row, 1

    with _patch_attr(SQLModelSourceRepository, "heal_execution_receipt_executed", _heal_stamps_ftd):
        _run_case("2A.PERTURB_STAMP_FTD", NODE_2A, expected_rc=1)

    orig_sweep_2a = sup.ScheduledFireSupervisor.sweep_once
    call_count_2a = {"n": 0}

    async def _reclaim_after_tick1_2a(self):
        call_count_2a["n"] += 1
        out = await orig_sweep_2a(self)
        if call_count_2a["n"] >= 2:
            out.candidates = 1
            with Session(self._source_repo._real.engine) as session:
                session.exec(
                    text(
                        "UPDATE schedule_executions "
                        "SET status = 'dispatched', redrive_attempts = redrive_attempts + 1 "
                        "WHERE execution_id = 'exec-bt-done'"
                    )
                )
                session.commit()
            await self._redrive({"execution_id": "exec-bt-done", "schedule_id": "sched-bt-done"})
        return out

    with _patch_attr(sup.ScheduledFireSupervisor, "sweep_once", _reclaim_after_tick1_2a):
        _run_case("2A.PERTURB_RECLAIM_3TICK", NODE_2A, expected_rc=1)

    _run_case("2A.RESTORE", NODE_2A, expected_rc=0)

    # ── Case (2B): Between-turns completed + absent JobItem (MQ began) ────
    _run_case("2B.BASELINE", NODE_2B, expected_rc=0)

    with (
        _patch_attr(sup.ScheduledFireSupervisor, "_resolve_verdict", _no_delivery_verdict),
        _patch_attr(sup.ScheduledFireSupervisor, "_instance_status", lambda self, iid: "terminated"),
    ):
        _run_case("2B.PERTURB_INSTANCE_TERMINATED", NODE_2B, expected_rc=1)

    orig_resolve = SQLModelSourceRepository.resolve_execution_delivery

    def _resolve_stamps_ftd(self, execution_id, job_item_id=None, *, lookback_cutoff=None):
        verdict = orig_resolve(self, execution_id, job_item_id, lookback_cutoff=lookback_cutoff)
        with Session(self.engine) as session:
            row = session.get(ScheduleExecution, execution_id)
            if row is not None:
                row.status = ExecutionStatus.FAILED_TO_DISPATCH.value
                session.add(row)
                session.commit()
        return verdict

    with _patch_attr(SQLModelSourceRepository, "resolve_execution_delivery", _resolve_stamps_ftd):
        _run_case("2B.PERTURB_STAMP_FTD", NODE_2B, expected_rc=1)

    orig_resolve_svc = sup.ScheduledFireSupervisor._resolve_verdict
    call_count_2b = {"n": 0}

    async def _reclaim_on_tick2_2b(self, candidate, lookback_cutoff, result):
        call_count_2b["n"] += 1
        if call_count_2b["n"] >= 2:
            # Force NO_DELIVERY after tick 1 so ticks 2..4 re-claim and call cb.
            with Session(self._source_repo._real.engine) as session:
                session.exec(text("DELETE FROM message_queue WHERE message_id = 'msg-bt-abs'"))
                session.commit()
            return DeliveryVerdict(LineageVerdict.NO_DELIVERY)
        return await orig_resolve_svc(self, candidate, lookback_cutoff, result)

    with _patch_attr(sup.ScheduledFireSupervisor, "_resolve_verdict", _reclaim_on_tick2_2b):
        _run_case("2B.PERTURB_RECLAIM_3TICK", NODE_2B, expected_rc=1)

    _run_case("2B.RESTORE", NODE_2B, expected_rc=0)
    print("ALL_NONVACUITY_CHECKS_OK")


if __name__ == "__main__":
    main()
```
