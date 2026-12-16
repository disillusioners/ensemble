# FINAL GATE (wave 1) — feature/system-schedule-row-class — 2026-12-16

- Lane: `feature/system-schedule-row-class` @ `0cc49ca21a02a8d740d917c935fe8c6170e75c37` (merge #3 onto latest `8951d4d9e`)
- BASE: `origin/latest` = `8951d4d9eb94d4596728d0174db4586d9a49aa8b` (merge-base == BASE; 20 ahead / 0 behind)
- Worktree: `/home/nea/ensemble-src-wt-merge-disk-metric-alert` (verification-only; no tracked file modified)
- Evidence root: `.gate-scratch-w1/` (this gate's own scratch; the pre-existing untracked `.gate-scratch/` was never read/written/deleted)
- Verdict: **PASS — no BLOCKERs** (item 1 measured digest 11 net-new → classified 0 lane-caused; see §1)

## Per-item results

| # | Item | Verdict | Evidence (command → salient output) |
|---|------|---------|--------------------------------------|
| 1 | Full suite vs base, net-new = 0 | **PASS (classified)** | head 48,508 collected / 47,395 P / 630 F / 109 E / 366 S / 8 X; base 48,329 / 47,136 / 651 / 111 / 423 / 8; base-absent 179 (12 lane-added test files); BARE-ID digest head 739 / base 762 / both 728 → **measured net-new 11, resolved 34, comparator exit 1**; adjudication: 2 gate-scratch instrument artifacts, 2 base-overlay-masked pre-existing reds, 4 symmetric flakes, 3 composition artefacts → **0 lane-caused**. Closure delta 0 both legs; wall 70.8 / 70.7 min. |
| 2 | Verb × surface vs chokepoint | PASS | `schedule_row_class.py` chokepoint consulted before every mutation on every surface (REST schedules/sources/settings, tools, service, supersede release R5/R13, GC scan + archive legs, legacy raw-SQL delete); typed codes per surface (403 + `code`; tool `ERROR: …`). NB-1: `DELETE /api/sources/{id}` + sources start/stop refuse a system row only by TYPE (`_reject_scheduler_lifecycle` → 400) — unreachable today (every system row is `source_type="scheduler"`). |
| 3 | Settings-lock write-path completeness | PASS | `SYSTEM_LOCKED_KEYS` enumerated from `MANAGED_KEYS` (`limits.disk_watchdog_*`, 6 keys); `set_override` AND `clear_override` refuse (`SYSTEM_SETTING_READ_ONLY`); REST 403 + tool echo; `settings_get` lock indicator. NB-3: a pre-lock DB override row is un-clearable in-app (operator-only cure). NB-4: invalid value on a locked key answers 422 not 403. |
| 4 | Host-env-only override never reaches hard delete | PASS | `ENSEMBLE_SYSTEM_OWNED_WRITE_OVERRIDE` read only from process env (single read site); hard-delete paths (GC candidate scan, GC archive+delete, legacy raw-SQL delete) never consult it → override unlocks SOFT verbs only. NB-7: invariant unpinned (holds by code shape). |
| 5 | Seeder identity / no-instance-binding / convergence | PASS | identity = `config.system_key` (never label) + flag; converges in place (same `source_id`); adopts the pre-existing 2026-12-13 row; unreadable scan refuses to mint; fail-soft at boot; never writes `instance_mappings`; `start=False` (central boot filter starts it). Boot smoke leg C proves drifted-row convergence + label-squatter non-adoption. |
| 6 | GC fixes + status-blind classification | PASS | classification = flag `is True` OR non-blank `config.system_key`, never status; both GC decision points exempt; `system_key`/`system_owned` cannot be set via create/PUT (shared promotion guard + strip); strict `is True`; non-dict config safe. Pinned by `test_gc_system_row_exemption.py` (9 nodes) + `test_retention_never_touches_system_row.py` (13 nodes). |
| 7 | Run-now ≡ auto-fire fence path + K4(a) pins | PASS | run-now delegates to the OWNER's `run_now` (fresh tick → evaluator → `pre_dispatch` → dispatch); caller gate → owner resolution → evaluator; typed taxonomy (8 codes); K4(a) static pins 8/8 + behavioral pins green; no pin weakened vs base. |
| 8 | FE honesty | PASS | event-driven rows render `event-driven · fires on …` and never a timestamp (`@if (eventDriven())` before the next-run branch); typed refusal banner via `formatApiRefusal` (code + message); RUN NOW disabled with "Run Now is an Ari action — ask Ari". |
| 9 | Harness non-tautology | **PARTIAL (non-blocking)** | 2 mutants SURVIVED the acceptance harness: H1 (drop `is_system_row` key-only leg) and H3 (delete both GC exemption legs) — the harness's seeded row carries both signals and its GC node exercises R5/R13, not `gc_find_candidates`/`gc_archive_and_delete`. Both mutants are KILLED by the unit suites (5 failed each). |
| 10 | Migrations untouched vs base | PASS | `git diff --name-only 8951d4d9e..HEAD \| grep -i migration` → empty; `git diff --stat 8951d4d9e..HEAD -- daemon/migrations/` → empty; 159 .sql files base == head. |
| 11 | Version files byte-identical to latest | PASS | `git diff --exit-code 8951d4d9e..HEAD -- pyproject.toml uv.lock frontend/package.json frontend/package-lock.json daemon/__init__.py daemon/version.py` → exit 0. |
| 12 | The acceptance pack | PASS | `timeout 300 bash tests/packs/fresh_install_disk_watchdog_acceptance.sh` → `13 passed, 27 warnings in 36.33s`, rc=0 (13 collected, non-vacuous). |
| 13 | FE suites + tsc + real browser | PASS | app `tsc --noEmit -p tsconfig.app.json` rc=0; jest schedule suites 6/7 green (107 passed / 3 failed — the 3 are pre-existing DST fixture rot in unmodified `schedule-create-dialog.component.spec.ts`); real Chromium `/schedules` 3/3 PASS (system row visible, read-only, RUN NOW disabled, no "Next run:" despite bogus `next_run_at`, typed refusal banner via stubbed 403). Screenshots: `.gate-scratch-w1/fe/schedules-system-row.png`, `schedules-drawer-system.png`, `schedules-drawer-refusal.png`. |
| 14 | Boot smoke + seeder idempotency + convergence | PASS | throwaway PG16 + source boot on scratch port: ready in ≈19 s (`livez`/`readyz` 200, v0.32.81); seeder outcome `minted` (1 row, `system_owned=t`, `enabled=t`, `autostart=t`, `instance_mappings=0`); second boot `adopted`, count 1, same id; drifted row `converged` in place, label squatter untouched; teardown clean, live ports/DB untouched. |
| 15 | Mutation spot-checks | PASS | 5 mutants KILLED (H2 locked-set emptied; P1 chokepoint assert no-op; P2 seeder identity-by-label; P3 clear_override lock removed; P4 `import subprocess` in disk_watchdog) — each RED on the named node, restore sha256 PRE==POST, GREEN rerun. |
| 16 | Previously-fixed reds stay green | PASS (all green / pre-existing) | 18 legs: 374 passed / 1 failed (`test_module_level_inputs_a.py` view_write fixture — byte-identical at base) + `tests/test_tool_usage_artifacts_payload.sh` 71 passed / 16 failed (stage.sh manifest heredoc — byte-identical at base). Shape-A release/skip 12+18+29 green; pin compositions 43+13+28 green; spawn-site re-pin 20/20; seal re-pin 15/15 + sealed tripwire 28/28; migration parser 13/13; artifact regenerations green; hermetic degraded-measurement 19/19. |

## Full-suite numbers (item 1)

- HEAD: 48,508 collected / 47,395 passed / 630 failed / 109 error / 366 skipped / 8 xfailed — closure delta 0.
- BASE: 48,329 collected / 47,136 passed / 651 failed / 111 error / 423 skipped / 8 xfailed — closure delta 0.
- base-absent: 179 node ids in 12 lane-added test files (additive; no base result by construction).
- BARE-ID digest: head 739 / base 762 / both 728 → **measured net-new 11**, resolved 34, `sweep_digest_verdict.sh` exit 1.
- Adjudication of the 11 (all non-lane): 2 gate-scratch instrument artifacts (`test_lcancheck_family_separation.py::…test_s3_whole_tree_census`, `test_sentinels.py::…test_vocabulary_absent_from_scoped_repo_walk` — pass 2/2 on HEAD with scratch relocated out of the tree); 2 base-overlay-masked pre-existing reds (`test_source_gc_repository.py::…test_the_frontend_ui_lane_drift…`, `test_nest_report_rest_route.py::…test_the_metrics_router_source_is_untouched…` — FAIL 2/2 at a real detached base worktree, identical to HEAD); 4 symmetric flakes (11 pooled rounds: head 3/11, base 2/11); 3 composition artefacts (3/3 PASS in isolation on both sides).

## Mutation spot-check results

| mutant | target | result |
|---|---|---|
| H1 | `is_system_row` drop key-only leg | SURVIVED harness (13/13) — KILLED by unit suite (5 failed) |
| H2 | `SYSTEM_LOCKED_KEYS = frozenset()` | KILLED (harness: settings_set node) |
| H3 | delete both GC exemption legs | SURVIVED harness (13/13) — KILLED by GC unit suite (5 failed) |
| P1 | `assert_row_mutable` early return | KILLED (7 parameterizations) |
| P2 | seeder identity by label | KILLED (3 nodes) |
| P3 | `clear_override` lock removed | KILLED (2 nodes) |
| P4 | `import subprocess` in disk_watchdog | KILLED (static no-subprocess pin) |

## Browser check evidence (item 13)

- Real Chromium (Playwright, `ng serve` on 14255, ALL `/api/**` stubbed, no daemon/DB): `/schedules` shows both rows; system card `data-owner="system"` badge; RUN NOW disabled + "Run Now is an Ari action — ask Ari"; Edit/Delete disabled; no start/stop; "event-driven · fires on disk.used_ratio ≥ 0.9" and **no "Next run:" row** despite a bogus `next_run_at`; user row shows "Next run:" + enabled controls; drawer: system Trigger Now disabled, user Trigger Now → stubbed 403 → `role="alert"` banner `SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED: REFUSED — …`.
- Screenshots: `.gate-scratch-w1/fe/schedules-system-row.png`, `schedules-drawer-system.png`, `schedules-drawer-refusal.png`.

## Boot smoke evidence (item 14)

- Boot wall clock ≈19 s to `/readyz` 200 (Boot SLO 120 s is reference only).
- Leg A fresh install: `disk_watchdog_backstop_v1=minted source_id=37c5758b-…`; row `system_owned=t`, `status=starting`, `enabled=t`, `autostart=t`, `config.system_key=disk_watchdog_backstop_v1`, `instance_mappings=0`.
- Leg B idempotency (second boot, same DB): `adopted` (no-op), count 1, same `source_id`.
- Leg C existing install: drifted row (`enabled=f`, `autostart=f`, `status=stopped`, dead cron, no condition) → `converged` in place (same id, count 1, registry shape restored); label squatter untouched.
- Leg D teardown: only started PIDs stopped; ports 15000/16000 free; live 9797/9798/7979/5432 only inspected, never signalled.
- Environment note: the daemon's own RamGuard boot sweep SIGTERM'd the scratch PG (same cgroup) on the first attempt; all legs ran with `ENSEMBLE_RAM_GUARD=0` (environment workaround, not a feature finding).

## Not verified / residuals

- Item 1 as-measured digest is **not clean** (comparator exit 1, 11 net-new). Classification says 0 lane-caused, but a strict as-measured reading is FAIL; a whole-tree re-run with scratch relocated outside the worktree would cost ~2.4 h and would clean only the 2 instrument artifacts. Decision: recorded as PASS-with-adjudication; the leader may order the re-run if an as-measured clean digest is required.
- The 3 xdist composition artefacts were not re-run inside a full second sweep (isolation 3/3 both sides is the only evidence).
- The 34 base-only "resolved" reds were not individually adjudicated (not part of the net-new metric).
- `tests/performance/test_message_api_cost.py` was NOT excluded (the recipe's note is stale at this tip); both perf files completed inside shard 00.
- The 2 harness-scope mutation survivors (H1, H3) are coverage gaps in the acceptance harness, not product defects; both properties are pinned by unit suites.
- Unpinned invariant: "host-env override never unlocks a hard delete" holds by code shape only (no test).

## Non-blocking findings (for the lane owner)

1. **FE sanctioned surface not extended**: the lane's 12 new/changed `frontend/` paths are not in `FRONTEND_UI_LANE_SANCTIONED_FILES` (`tests/unit/repositories/test_source_gc_repository.py:819`) — the F-1 maintenance rule ("extend the sanctioned surface in the same change that touches it") was not applied; the pre-existing red pin's offender set grew 21 → 33. Suggested fix: add the 12 paths in the same change.
2. NB-1/NB-2: `DELETE /api/sources/{id}` and sources `start`/`stop` refuse a system row by TYPE only (pre-row-class code `SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED`), not via the row-class chokepoint — unreachable today (all system rows are `source_type="scheduler"`); suggested hardening: `assert_row_mutable(existing, verb=VERB_DELETE)` + a `_is_system_row` leg in `repository.delete_source_config`.
3. NB-3: a pre-lock `limits.disk_watchdog_*` DB override row is un-clearable through any interface (operator-only cure).
4. NB-5: a planted key-only row (no flag) makes the seeder mint a second row with the same `system_key` (both classify SYSTEM).
5. NB-6: raw disable paths (`sources/registry.py:778`, `tools/self_alarm.py:1121`) bypass the chokepoint but cannot reach a system row today.
6. NB-7: no pin for "override never unlocks hard delete" (candidate test to add).
7. Pre-existing base reds surfaced by this gate (not lane-caused, byte-identical at base): `test_scheduling_registration.py` ×4 (category list-vs-string), `test_module_level_inputs_a.py` ×1 (stale `view_write.path` fixture), `tests/test_tool_usage_artifacts_payload.sh` ×16 (stage.sh manifest heredoc env), `schedule-create-dialog.component.spec.ts` ×3 (DST fixture rot), spec-project tsc baseline (996 errors).

## Environment disclosures

- Host RAM guard repeatedly refused/killed executions (`budget-reservation-saturated`, `cgroup-oom-kill`); all workers retried with backoff; one width-8 shard attempt was OOM-killed and re-run at width 4.
- Total gate wall ≈ 3 h (two 70-min legs + pack/FE/boot/mutation legs), vs the Tier-2 ≤90-min advisory — reported loudly, not stopped.
- No tracked file was modified, staged, committed or pushed; `install-audit.jsonl` sha256 identical pre/post.
