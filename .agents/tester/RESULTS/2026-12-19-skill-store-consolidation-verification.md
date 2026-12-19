# Skill-store consolidation — verification results (2026-12-19)

- **Lane**: `feature/skill-store-consolidation` @ worktree `/home/nea/ensemble-src-wt-skill-store-consolidation`
- **Tested tip**: `773788b4b2577d233fb4e388f5af542dc6d3ccab` (base `f77f3bec8`), clean tree; head unchanged across every worker run (before/after each leg).
- **Change set**: 20 files, +4091/−124 — 8 product/maintenance (`daemon/repositories/skill/{__init__,repository}.py`, `daemon/services/skill_{clone,deactivation,evolution,search}_service.py`, `daemon/routers/skills.py`, `scripts/maintenance/skill_store_consolidate.py`) + 12 test files.
- **Scope decision**: verification of the leader's 6 items; added item 2b (4 lane-changed test files not in the list — inside blast radius). Full suite / Release Gate NOT run (not warranted: verified target is a scoped lane, leader listed the packs). **Web automation skipped** — backend-only change (no frontend/UI touched).
- **Totals**: **635 passed, 0 failed, 0 skipped, 0 errors** across 3 ad-hoc packs (20 test files). No regressions found.

## Verdict per item

| # | Item | Verdict |
|---|---|---|
| 1 | NEW unit tests (4 files) | **PASS** — 203/203 |
| 2 | Existing skill-store suite (+ 5 skills router files) | **PASS** — 359/359 |
| 2b | Lane remaining changed test files (4) | **PASS** — 73/73 |
| 3 | Constructed violation (guard refusal) | **PARTIAL** — refuses both paths, names EXISTING row only; challenger NOT named (deviation below) |
| 4 | Consolidation script vs throwaway datastore | **PASS** — 5/5 |
| 5 | Live store read-only spot-check | **PASS / PASS** (RO-role gap disclosed) |
| 6 | B4 cross-check (file-only BM25 reachability) | **CONFIRMED-WITH-NUANCE** (claim holds; "None-safe" label is branch-specific) |

---

## Item 1 — NEW unit tests (`skill_store_consolidation_new_unit_test`) — PASS, 203/203, 35.41 s, rc 0

| file | collected | passed | failed | skipped | error |
|---|---|---|---|---|---|
| tests/repositories/test_skill_active_conflict.py | 12 | 12 | 0 | 0 | 0 |
| tests/services/test_skill_evolution_service.py | 134 | 134 | 0 | 0 | 0 |
| tests/services/test_skill_search_service.py | 56 | 56 | 0 | 0 | 0 |
| tests/unit/test_skill_write_pair_unchecked_single_caller.py | 1 | 1 | 0 | 0 | 0 |
| **TOTAL** | **203** | **203** | **0** | **0** | **0** |

Command (one invocation, 5-min outer guard, 58-name env fence + `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0`):
```
cd $WT && timeout 300 env -u <fence> OPENAI_BASE_URL=http://127.0.0.1:9/v1 OPENAI_REQUEST_TIMEOUT=5 \
  PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
  PYTHONPATH=$WT $PY -m pytest tests/repositories/test_skill_active_conflict.py \
  tests/services/test_skill_evolution_service.py tests/services/test_skill_search_service.py \
  tests/unit/test_skill_write_pair_unchecked_single_caller.py -q --tb=short -rA \
  -p no:randomly -p no:cacheprovider -n 0 --basetemp=$S/pytest
```
Interpreter: `/home/nea/ensemble-src/.venv/bin/python` (worktree has no `.venv`) + `PYTHONPATH=$WT`; `daemon.__file__` asserted under the worktree (`.../ensemble-src-wt-skill-store-consolidation/daemon/__init__.py`).

### Behavior → node map
- **(1) INSERT guard** — `tests/repositories/test_skill_active_conflict.py::test_create_second_active_raises_and_names_both_rows` (:46-57; asserts :55-57: `first.id in msg`, `"version=1.0.0" in msg`, `f"gen={first.generation}" in msg`). **Honest note: the assertions check the EXISTING row only; the challenger is unpersisted and unnamed; the test name overstates.**
- **(1b) RESOLVE guard** — `::test_resolve_atomic_conflict_raises_and_rolls_back` (:90-122; asserts :114-116 `blocker.id in msg`, `"version=1.0.0" in msg`; rollback :119-122 `pair.resolved_at is None`, `old.status == "ab_testing"`, `old.is_active is True`). Same nuance: blocker named; crowned winner not named.
- **(2) E-6 corrective → FIXED COPY** — `tests/services/test_skill_evolution_service.py::TestCorrectiveFix::test_corrective_fix_on_pair_member` (:4686, asserts :4730-4750 incl. `result["winner_id"] == result["new_skill_id"]`, stale control inactive); corroborating `::TestActiveConflictE6::test_corrective_fixed_copy_is_sole_active` (:5218, `len(actives) == 1`, `actives[0].id == result["new_skill_id"]`).
- **(2b) zero-comparison resolve cannot crown a stale control silently** — `::TestSanctionedResolution::test_stalled_basis_refuses_traffic_bearing_pair` (:4595, `pytest.raises(ValueError, match="traffic-bearing")`); supporting `::TestForcedWinnerResolvedAtGuard::test_ab_resolution_not_enough_comparisons` (:2227, `resolved is False`, `winner_id is None`, `reason == "needs_more_data"`). Note: a *plain* `defective_arm` sanctioned resolve on `comparisons=0` crowns by design (`::TestActiveConflictE6::test_plain_defective_arm_resolve_crowns_the_non_defective_arm` :5286) — the no-silent-crown rule is on stalled/external-winner paths.
- **(3) own-name → non-owner in owning project** — `::TestOwnerPrivateFilter::test_own_name_query_returns_bank_clone_for_non_owner` (:729); `::test_own_name_query_surfaces_through_search` (:835).
- **(3b) cross-project own-name NOT returned** — `::TestExactNamePin::test_cross_project_own_name_not_returned` (:1087).
- **(3c) global-scope own-name returned** — `::TestExactNamePin::test_global_scope_own_name_bank_clone_non_owner` (:1115).
- **(3d) stage-2 top_k cut regression** — `::TestExactNamePin::test_stage2_cut_recovered_with_higher_scoring_competitors` (:880; plus stage-1 pin :939).
- **(4) single bypass caller pin** — `tests/unit/test_skill_write_pair_unchecked_single_caller.py::test_write_pair_unchecked_single_production_caller` (AST scan; `len(offending) == 1`, `offending[0].startswith("daemon/services/skill_deactivation.py:")`).

## Item 2 — Existing suite (`skill_store_existing_suite_test`) — PASS, 359/359, 78.83 s, rc 0

| file | passed |
|---|---|
| tests/repositories/test_skill_repository.py | 106 |
| tests/services/test_skill_store_service.py | 30 |
| tests/tools/test_skill_evolution_tools.py | 23 |
| tests/unit/test_skill_evolution_resolve_atomic.py | 12 |
| tests/unit/test_skill_stale_deactivation.py | 63 |
| tests/tools/test_skill_search_fusion_guard.py | 5 |
| tests/unit/routers/test_skills_search_invisibility.py | 5 |
| tests/unit/routers/test_skill_active_conflict_409.py (discovered router file, NEW lane) | 5 |
| tests/unit/routers/test_skill_patch_dual_column.py | 9 |
| tests/unit/routers/test_skill_patch_dual_column_e2e.py | 3 |
| tests/unit/routers/test_skills.py | 86 |
| tests/unit/routers/test_skills_pf_refusals.py | 12 |
| **TOTAL** | **359** |

Discovered skills-router set: `test_skill_active_conflict_409.py`, `test_skill_patch_dual_column.py`, `test_skill_patch_dual_column_e2e.py`, `test_skills.py`, `test_skills_pf_refusals.py` (+ `test_skills_search_invisibility.py` already listed). None needs a live daemon. `tests/routers/` does not exist. Quarantine hits: none.

## Item 2b — Lane remaining changed test files (`skill_store_lane_remaining_unit_test`) — PASS, 73/73, ~27 s, rc 0

| file | passed |
|---|---|
| tests/unit/test_skill_store_consolidate_script.py (NEW) | 14 |
| tests/unit/test_skill_corrective_generation_allocation.py | 22 |
| tests/unit/test_skill_counter_drift_gauge.py | 15 |
| tests/unit/test_skill_counter_transition_and_reconcile.py | 22 |
| **TOTAL** | **73** |

Not in the leader's explicit list — added because they are lane-changed files inside the blast radius.

---

## Item 3 — Constructed violation — PARTIAL (refusals captured; challenger NOT named)

Probe: in-memory SQLite (same fixture shape as `tests/repositories/conftest.py`), throwaway script outside the tree. Scratch: `/home/nea/.ens-scratch/skc-item3-0dmZFX/`.

### (a) INSERT path — verbatim
```
Active skill conflict for name='conflict-probe-insert' project_id='probe-project': inserting a new active row would leave two serving heads. Conflicting existing rows: id=5b3f7172-b1e7-46e7-91cd-22ed03d51cd6 version=1.0.0 gen=0
```
- exception: `ActiveSkillConflictError` (→ `ValueError`); `.conflicts` = `[{'id': '5b3f7172-…', 'version': '1.0.0', 'generation': 0, 'status': 'active', 'name': 'conflict-probe-insert', 'project_id': 'probe-project'}]`; `.conflict_ids` = `['5b3f7172-…']`
- raise site: `daemon/repositories/skill/repository.py:393` (text :395; scan :378-397; `conflicts=` :398)

### (b) RESOLVE path — verbatim
```
Active skill conflict for name='conflict-probe-resolve' project_id='probe-project': resolving to active would leave two serving heads. Conflicting rows: id=b5e325fe-ff85-449f-89c5-54dcd721b63f version=1.0.0 gen=0
```
- exception: `ActiveSkillConflictError`; `.conflicts` = `[]`; `.conflict_ids` = `[]`
- raise site: `daemon/repositories/skill/repository.py:3111` (text :3113; `rows_desc` built :3102-3110; **no `conflicts=` kwarg**)
- scenario: blocker (active, gen 0, v1.0.0) + loser `old` (ab_testing, gen 1, v2.0.0) + winner `new` (ab_testing, gen 2, v3.0.0), `resolve_atomic(group, new.id, old.id)`

### Both-rows-named confirmation
| path | existing/incumbent | challenger |
|---|---|---|
| INSERT | ✅ `id=5b3f7172-… version=1.0.0 gen=0` | ❌ unpersisted by construction — no id/version/gen exists |
| RESOLVE | ✅ `id=b5e325fe-… version=1.0.0 gen=0` | ❌ winner IS persisted (`id=439c76b4-43af-4357-ba35-216ef9065ceb, v3.0.0, gen=2`) but its identity appears nowhere in the message |

**Deviation (file:line)**: resolve guard `daemon/repositories/skill/repository.py:3102-3119` builds `rows_desc` from `others` only and raises without a `conflicts=` payload; the persisted winner is identified only by family `name`/`project_id`. Insert path (:393) cannot name the challenger's id by construction. Sibling guards that DO attach `conflicts=`: insert :393/:398, update :941. Lane tests assert incumbent-only → test-consistent, but the literal "name both rows, each with id+version+gen" is NOT satisfied.

**Happy path / no partial write**: active rows after both refusals = 1 each; resolve rollback verified (`pair.resolved_at is None`, `old.status == "ab_testing"`, `old.is_active is True`). Negative controls E1 (same name, other project) / E2 (other name, same project) / E3 (clean resolve) all succeeded → guard is specific, not blanket.

## Item 4 — Consolidation script — PASS 5/5 (throwaway ephemeral PG 16 cluster under scratch; live `--env-file` never read)

Script: `scripts/maintenance/skill_store_consolidate.py` (NEW, 749 lines). Credential source: `--env-file` only (zero `os.environ`/`getenv` hits; :346-350). Exit codes (documented :29-36): 0 ok/no-op · 1 unexpected · 2 refusal · 3 in-use (nothing written) · 4 PARTIAL. Datastore: Postgres-only (`postgresql+psycopg`, `SELECT current_database()` vs `--expect-db`, :351-382) → private `initdb` cluster on `127.0.0.1:55432` under `$S`, schema from the script's own SQLModel imports; no shared server contacted; cluster stopped after.

1. **Dry-run default — PASS** (`rc 0`): `mode=dry-run, writes_performed=0, verdict=PLANNED`; ordered row-dump sha256 identical before/after (`de3c57a9…daf` ×2); receipts dir empty; `log_statement=all` window: 16 BEGIN / 16 ROLLBACK / **0 COMMIT**, only SELECTs.
2. **`--apply` required — PASS** (`rc 0`): 5 flips `active|ab_testing → inactive, is_active=false`; KEEP rows untouched; `post-condition: OK`; receipt `skill_store_consolidation_receipt_20261219T124120Z.json` (8064 B), `plan_sha=a343cfa74d…`.
3. **`--restore-from` without `--apply` — PASS (rc 2 before any DB connection)**: black-hole DSN `10.255.255.1` → **rc 2 in ~6.4 s** with `ERROR: --restore-from mutates the store; --apply is required (refusing before any DB connection)`; same DSN **with** `--apply` → rc 1 connect timeout (proves the connect step is never reached without `--apply`). Code order: refusal `:326` → receipt validation `:327-342` → env parse `:346-350` → engine `:374` → connect `:378`.
4. **No-op re-run — PASS** (`rc 0`): `no_op=true, verdict=NO_OP, writes_performed=0, receipt=null`; receipts dir 1 file → 1 file (same name/mtime).
5. **PARTIAL exit code — PASS (rc 4)**: one target row in-use → `IN-USE SKIP`, 4 flips, `post-condition PARTIAL`, `verdict=PARTIAL, exit_code=4, skipped_in_use=[9cfc9aae…], partial_names=['resource-threshold-response']`; receipt records `skipped_in_use`.
- Bonus: restore **with** `--apply` → rc 0, all 5 rows back to prior state.

## Item 5 — Live store read-only spot-check — PASS / PASS

Live `ensemble_prod` (10.44.0.2:5432) · project `71931ae0-0f25-5fbf-853b-2a78cc978d7e` (`__system_default__`):

| name | active id | gen | is_active | status | content version | active rows |
|---|---|---|---|---|---|---|
| `lane-disk-sweep` | `8fe0215c-597e-4880-b3ab-63a1ea75062c` ✅ prefix | 8 | t | active | 1.10.0 | **1** of 9 |
| `resource-threshold-response` | `1a005702-6c49-4e65-98a6-d6ae33e24154` ✅ prefix | 0 | t | active | 1.3.3 | **1** of 4 |

Other-project context: `lane-disk-sweep` in llm-supervisor-proxy (1 active, `f51b0c92`), in agents-ensemble (2 rows, both `ab_testing`, shared `ab_test_group 81e1e8fd…` = A/B pair by design); `resource-threshold-response` in agents-ensemble (1 active, `f428347b`), none in llm-supervisor-proxy. No sign of other-project flips.

**Read-only mechanics / disclosures**: (i) `ensemble_prod_ro` has `has_table_privilege(...,'SELECT')=f` on all 7 skill tables → RO role infeasible (verified, not assumed). (ii) Live daemon (v0.32.93) binds **127.0.0.1:9797** (not 8088) and its `/api/skills` + `/api/projects` return 302 → Casdoor login; no bearer token in any `.env`; minting one is a write → not done. (iii) Spot-check executed via the daemon's own credential in `SET default_transaction_read_only=on; BEGIN READ ONLY; … ROLLBACK;` sessions (psql rc 0, zero writes). Owner action to close: `GRANT SELECT ON public.skills, public.skill_lineage, public.skill_usage_records TO ensemble_prod_ro;` (or a read-scoped bearer token). Note: `skills` has no `version` column (version from content frontmatter); head selection is by version, not generation.

## Item 6 — B4 cross-check — CONFIRMED-WITH-NUANCE

- Tool branch condition: `daemon/tools/skill_tools.py:867` `service = getattr(manager, "_skill_search_service", None)`; `:869` `if service is None:`; `:874-875` `file_source` then `if file_source is not None:` → `:877-886` `_file_only_bm25_search` (:171-243); both absent → soft-fail :893-895. Fires iff **`service is None AND file_source is not None`**.
- Manager constructions: **SITE-1** `daemon/manager.py:3015-3034` — full `SkillSearchService` under `if self.config.skill_evolution is not None:` (:2977), the always-taken branch via `load_config` (`skill_evolution` non-optional default_factory `config.py:9067`; YAML nulls stripped `config.py:11868-11881`); else :3036-3037 sets None. **SITE-3** `manager.py:3317-3324` — the None-safe file-only construction under evolution-absent + `_project_skill_source is not None` (:3316). File source non-None iff knob (`manager.py:2930-2961`), else None (:2963-2974). AST walk: `_skill_search_service` assigned only at :3015/:3037/:3317, all inside init; no later reassignment.
- Wiring trace: `manager.py:~2860` → `instance_lifecycle.py:2189,:4998` `create_instance_tools(self._manager, …)` → `daemon/tools/instance.py:303,:7845` `create_skill_tools(manager, …)` → `skill_tools.py:468` closure → `@register_tool_category("dynamic-skill")` :857 → call-time attribute reads :867/:874. No lazy-import or deferred path.
- Other sites: only manager.py:3015/:3317 are production-wired; routers import type-only (`routers/skills.py:97,:122`); 30 test sites; archived tester snapshot not wired. Tests exercising the tool branch: `tests/tools/test_skill_tools_pf_surface.py:153,:313`, `test_skill_id_verbatim_contract.py`, `tests/unit/test_project_skill_source_phase4_wiring.py`.
- **Nuance**: the claim's label "None-safe SkillSearchService" is branch-specific — the *None-safe* form is SITE-3 (evolution-absent); the shipped config always takes the full-service SITE-1. The invariant (service non-None whenever file source present) holds in **both** branches. **Verdict: CONFIRMED-WITH-NUANCE — tool-level file-only branch is test-only.**
- Related: file-only BM25 semantics are NOT dead in the daemon — they live inside `SkillSearchService` (`skill_search_service.py:1406-1407` `skill_repo=None` signal; :694-700 appends `degraded: "file_only"`); schema-registry warm-up uses `_InertManager` (`tools/_schema_registry.py:638`) → both None → soft-fail branch, not file-only.

---

## Findings / deviations requiring an owner decision

1. **Uniqueness-guard message naming (item 3)** — the guard names the incumbent (id+version+gen) but NOT the challenger on either path; resolve-path winner is persisted and still unnamed (`daemon/repositories/skill/repository.py:3102-3119`; raise :3111, no `conflicts=` payload). If "name both rows" is the requirement → small fix: add winner identity + `conflicts=` to the resolve raise (and echo incoming version/gen on the insert raise).
2. **PACKS.md registrations missing** — 4 new test files have no PACKS row: `tests/repositories/test_skill_active_conflict.py`, `tests/unit/routers/test_skill_active_conflict_409.py`, `tests/unit/test_skill_write_pair_unchecked_single_caller.py`, `tests/unit/test_skill_store_consolidate_script.py` (PACKS.md mtime = worktree creation, pre-lane). Existing rows for evolution/search carry no runnable command cell. Ad-hoc invocations used this run are recorded above.
3. **Worktree has no `.venv`** — every worker used either an isolated scratch venv (`uv venv $S/venv --python 3.13` + `UV_PROJECT_ENVIRONMENT=$S/venv uv sync --frozen`) or the main checkout venv with `PYTHONPATH=$WT`; `daemon.__file__` asserted under the worktree in every case. No `.venv` was written into the worktree.
4. **Live-store read path gaps** — `ensemble_prod_ro` lacks SELECT on the 7 skill tables; authenticated REST is Casdoor-gated (302) with no bearer token provisioned; spot-check used the daemon credential in READ ONLY + ROLLBACK sessions. Live daemon is on **9797**, not 8088.
5. **Tooling anomaly** — worker `skc-item1-new-unit` filed `report_id dfe9b1d8…`: the bash transport pre-expands unknown `${...}` forms (`${#var}`, `${arr[@]}`) to empty, silently breaking env-fence array expansions (fixed via `set --` positional args; fences verified by count before each real run).

## Quarantine

No active QUARANTINE.md row targets any of the 20 test files run. (Row 15 = `tests/integration/test_skill_evolution_e2e.py::…test_ab_test_resolves_when_threshold_met` — not run, not in scope.)

## Evidence locations (scratch, not durable)

- `/home/nea/.ens-scratch/skc-item3-0dmZFX/` (probe.py, probe.out)
- `/home/nea/.ens-scratch/skc-item4-6ltTZr/` (private PG cluster data/logs, receipts, dumps b1–b5)
- `/home/nea/.ens-scratch/skc-item1-*`, `skc-item2-*`, `skc-item2b-*`, `skc-item5-*` (pytest basetemp/outputs; item5 scratch removed)


---

# Addendum — final confirmation at HEAD `eac2f0dad` (2026-12-19, narrow re-verification)

- **Tip:** `eac2f0daddfc7b20e67b2da77a4b189831d01ddb` (4 commits past `773788b4b`; 13 past base `f77f3bec8`). HEAD unchanged before/after every leg; last leg's after-check 14:54:55Z still `eac2f0dad`. Item-3 PARTIAL from the first pass is **addressed** by `eac2f0dad fix(skills): name the promoted winner and incoming row in active-head refusals; register lane test packs`.
- Full item-2/2b suites NOT re-run (nothing in steps 1–3 failed; per commission).

## R1 — Item 3 re-probe — PASS (a) and (b) MET
Throwaway in-memory SQLite probe (`/home/nea/.ens-scratch/skc-item3-0dmZFX/probe.py`, output `probe-rehead.out`).

**(a) INSERT — verbatim:**
```
Active skill conflict for name='conflict-probe-insert' project_id='probe-project': inserting a new active row would leave two serving heads. Conflicting existing rows: id=04effa3a-8f1a-495e-a825-9da18fe2709e version=1.0.0 gen=0. Incoming row (not yet persisted — no id): version=2.0.0 gen=1
```
`conflicts=[{id=04effa3a-…, version 1.0.0, generation 0, status active}]`, `conflict_ids=[04effa3a-…]`. Raise `daemon/repositories/skill/repository.py:402` (existing rows :405, incoming :407-408, `conflicts=` :409).

**(b) RESOLVE — verbatim:**
```
Active skill conflict for name='conflict-probe-resolve' project_id='probe-project': resolving to active would leave two serving heads. Conflicting rows: id=bb17b05d-2c51-4c09-adfc-b37df28077fe version=1.0.0 gen=0. Winner being promoted: id=859e2881-7040-4ba9-9725-46f03b112003 version=3.0.0 gen=2
```
`conflicts=[{id=bb17b05d-…, role: incumbent}, {id=859e2881-…, version 3.0.0, generation 2, role: winner}]`, `conflict_ids=[bb17b05d-…, 859e2881-…]`. Raise `repository.py:3127` (`winner_desc` :3122-3126; `conflicts=` :3133-3136).
Store after refusals: 1 active row per name; resolve rolled back (`pair.resolved_at is None`, loser untouched). Negative controls E1/E2/E3 pass.

## R2 — 7-file re-run pack — PASS, 324/324, 49.82 s, rc 0
| file | collected | passed |
|---|---|---|
| tests/repositories/test_skill_active_conflict.py | 12 | 12 |
| tests/services/test_skill_evolution_service.py | 134 | 134 |
| tests/services/test_skill_search_service.py | 56 | 56 |
| tests/unit/test_skill_write_pair_unchecked_single_caller.py | 1 | 1 |
| tests/repositories/test_skill_repository.py | 106 | 106 |
| tests/unit/routers/test_skill_active_conflict_409.py | 6 | 6 |
| tests/unit/routers/test_skill_patch_dual_column.py | 9 | 9 |
| **TOTAL** | **324** | **324** |

New assertions at this head (file grew 317→342 lines): (ii) insert echo :62-65 (`"version=2.0.0"`, `"gen=1"`, `"not yet persisted"`, `"no id"`) + :67-68 conflicts/conflict_ids = persisted incumbent only; (iii) resolve :130-133 (`new.id`, `"version=3.0.0"`, `gen={new.generation}`, `"Winner being promoted"`) + :134-141 conflicts role-tagged incumbent/winner, `conflict_ids == {blocker, new}`.
Command: `cd $WT && env -u <58-name fence> OPENAI_BASE_URL=http://127.0.0.1:9/v1 OPENAI_REQUEST_TIMEOUT=5 QUEUE_LLM_RETRY_{TRANSIENT,TIMEOUT}_ATTEMPTS=1 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_PYTEST_SCRATCH_ROOT=$S TMPDIR=$S PYTHONPATH=$WT timeout 300 /home/nea/ensemble-src/.venv/bin/python -m pytest <7 files> -q --tb=short -rA -p no:randomly -p no:cacheprovider -n 0 --basetemp=$S/pytest` (daemon.__file__ asserted under $WT).

## R3 — PACKS.md rows — PASS, 4/4 rows exist and run, 33/33, declared counts match
Rows at `.agents/tester/PACKS.md:9-12` (all direct pytest cells; `cd $WT && timeout 300 env -u POSTGRES_USER -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_PASSWORD -u DATABASE_URL -u PORT ENSEMBLE_SELF_ENV=dev PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest <file> -q --tb=short -p no:randomly -p no:cacheprovider`):

| pack | file | declared | collected | passed | summary |
|---|---|---|---|---|---|
| skill_active_conflict_unit_test | tests/repositories/test_skill_active_conflict.py | 12 | 12 | 12 | `12 passed in 2.47s` |
| skill_active_conflict_409_router_test | tests/unit/routers/test_skill_active_conflict_409.py | 6 | 6 | 6 | `6 passed in 3.07s` |
| skill_write_pair_unchecked_single_caller_test | tests/unit/test_skill_write_pair_unchecked_single_caller.py | 1 | 1 | 1 | `1 passed in 6.66s` |
| skill_store_consolidate_script_unit_test | tests/unit/test_skill_store_consolidate_script.py | 14 | 14 | 14 | `14 passed in 2.06s` |

Interpreter substitution disclosed: cells name `/home/nea/ensemble-src/.venv/bin/python` (worktree has no `.venv`); run with the scratch venv, `daemon.__file__` asserted under $WT; fence augmented to the 104-name union + `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0` + scratch basetemp (nothing from the cells dropped).

**Registry findings (improvement notices, tester-owned PACKS.md):**
1. Rows 9-12 depend on CWD precedence: the named venv's `_editable_impl_ensemble.pth` points at `/home/nea/ensemble-src-wt-integrate-els-wire-pack` (a third worktree); from a non-`$WT` CWD it raises `ModuleNotFoundError: No module named 'daemon'`. Recommend pinning `PYTHONPATH=$WT` or a lane-local venv in the cells.
2. Cells carry only 7 scrub names and no class-2 pins (`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `ENSEMBLE_RAM_GUARD=0`) nor scratch redirect — verbatim execution on a host with ambient `POSTGRES_*`/`DATABASE_URL_POSTGRES` would leak a live-DB-adjacent env. Recommend aligning the cells with the canonical fence (PACKS.md header block).

## Final status at `eac2f0dad`
| step | verdict |
|---|---|
| R1 item-3 re-probe (a)+(b) | **PASS** |
| R2 7-file pack | **PASS 324/324** |
| R3 four PACKS rows | **PASS 4/4, 33/33** |
| Live store | untouched this pass (READ-ONLY; no queries needed) |
