# HANDOFF-v2 — skill-delivery-truth (S1 deactivated-body injection fix + S2/S3/S4/probes/S5)

**Commission:** SKILL DELIVERY-TRUTH LANE (task slug `skill-delivery-truth`), project agents-ensemble `83da04de-a410-4fb5-9e92-251a99d28a52`.
**Route:** STANDARD (developer plans/splits/merges; coders author in module worktrees).
**Date:** 2026-12-02. **Developer instance:** `8f2d9de0-c3c4-4801-9733-a13fd7e5257e`.
**Complexity verdict (§2.5):** **medium** — one bounded serving-path fix in a single service + a house-style counter module + tests; the rest is analysis and committed docs with read-only DB. No schema migration, no capability grants, no `agents/*` edits. No handover raised.

## 0. MACHINE-CHECKABLE IDENTITY (read this first — this file is self-contained by design)

```
HANDOFF_PATH_ABS = /home/nea/ensemble-src-wt-skill-delivery-truth/.agents/shared/planning/sonic-team/skill-delivery-truth/HANDOFF.md
HANDOFF_PATH     = .agents/shared/planning/sonic-team/skill-delivery-truth/HANDOFF.md
INTEGRATION_BRANCH = feature/skill-delivery-truth
INTEGRATION_TIP    = 4313e232a284d2b7942b7ae48d4b355fb3a7d9d1
BASE               = 6b79cc9008947acd3bae85838c81ed70082e6241   (origin/latest at lane open, = tag v0.32.4^{})
DIFF_RANGE         = 6b79cc9008947acd3bae85838c81ed70082e6241..4313e232a284d2b7942b7ae48d4b355fb3a7d9d1
ORIGIN_LATEST_AT_SYNC = 4250b3849507acc3dc5bf0beeafdf58a10a37bdc  (merged into the integration branch — see §5)
```

**Module branches (all cut from BASE `6b79cc900`, all `merge --no-ff` into the integration branch):**

| slot | module | branch | tip sha (full) | verdict |
|---|---|---|---|---|
| 1 | s1-injection-servable | `sonic/skill-delivery-truth-s1` | `4e111b4b49f1e45811f51cc1fb75c1b18b918ac1` | DONE — code + counter + discriminating tests |
| 2 | s2-both-paths | `sonic/skill-delivery-truth-s2` | `c79a166638e7b51651c9e1b94ccc3d540735b3a7` | DONE — doc, both paths prepared, neither applied |
| 3 | s3-curation-candidates | `sonic/skill-delivery-truth-s3` | `8f3b2406555537f257d720193604059780f8d13a` | DONE — 136 candidates + ruled basis + csv |
| 4 | s4-family-counts | `sonic/skill-delivery-truth-s4` | `18a2b4e359ffb529544aecfa1099d673d7b98eeb` | DONE — per-family capture/use + csv |
| 5 | probes | `sonic/skill-delivery-truth-probes` | `0eaf18e8c45d3c28b4394efa8b0b8419e712c1d8` | DONE — P1 DEFECT / P2 NO |
| 6 | s5-defect-diagnosis | `sonic/skill-delivery-truth-s5` | `5d7b1956e9c7cab371dc7daeaaaffb0a0c260504` | DONE — D1 + D2 diagnosed, prepare-only |

**Release identity (this file is committed BEFORE the tag by construction — the staged 4-way sha is therefore recorded in the developer's FINAL REPORT, not here):** version `v0.32.6` (next free slot, re-derived at cut time), tag `v0.32.6` at the post-tip BUMP commit, pushed `origin <integration>:latest` FIRST then the tag by explicit refspec, staged detached at the tag. `v0.32.4` is BURNED (staged-then-evicted by the 07:19:39Z retention sweep) and `v0.32.5` is taken (`9077373194`); neither is re-cut.

## 1. Files touched across modules (union, per-module grouping preserved)

**s1 (code + tests) — 6 files, +1739/−49:**
- `daemon/repositories/skill/repository.py` (+121/−)
- `daemon/services/skill_injection_service.py` (+367/−)
- `daemon/services/skill_injection_metrics.py` (NEW, 185 lines)
- `daemon/services/skill_clone_service.py` (+174/−)
- `tests/unit/services/test_skill_injection_servable_predicate.py` (NEW, 737 lines)
- `tests/unit/services/test_skill_injection_metrics.py` (NEW, 204 lines)

**s2 (doc) — 1 file:** `.agents/shared/planning/skill-delivery-truth/S2-both-paths.md` (460 lines)
**s3 (doc + data) — 2 files:** `S3-curation-candidates.md` (537 lines), `S3-curation-candidates.csv` (136 rows × 25 cols)
**s4 (doc + data) — 2 files:** `S4-family-counts.md` (388 lines), `S4-family-counts.csv` (57 rows × 20 cols)
**probes (doc) — 1 file:** `probes.md` (284 lines)
**s5 (doc) — 1 file:** `S5-defects-diagnosis.md` (671 lines)

All artifact absolute paths are `/home/nea/ensemble-src-wt-skill-delivery-truth/.agents/shared/planning/skill-delivery-truth/<file>`.

**NOT this lane's files** (arrived via the mandatory `origin/latest` sync `4250b3849`, verified zero skill-subsystem churn): `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py` (the v0.32.5 bump) and the pointer-alias remedy lane (`scripts/upgrade/lib.sh`, `tests/packs/pointer_alias_remedy_path_test.sh`, `tests/unit/tools/test_pointer_alias_remedy_path.py`, its HANDOFF.md).

## 2. What changed

**The live bug (S1) is closed at every injection serving path.** ONE predicate now defines servability — `SkillRepository.is_servable_skill` (`daemon/repositories/skill/repository.py:176`) with `SERVING_STATUSES = {"active","ab_testing"}` (`:168`): **SERVABLE ⇔ NOT(`is_active` falsy) AND `status` ∈ the serving set.** An `ab_testing` row that is `is_active=True` is an A/B ARM and stays servable; `status='inactive'` (and every other non-serving status) is never served regardless of `is_active`; a duck-typed candidate carrying no `is_active` attribute (a project-file skill, a test fixture) is NOT treated as deactivated. Enforcement: (a) the search filter `_is_servable_skill` (`skill_injection_service.py:648/:678`); (b) the explicit `<meta>` path via the NEW `_gate_explicit_servability` (`:1009`, wired `:952`) with fallback `_resolve_servable_sibling` (`:1078`); (c) low-match name advertising over ALL rows via the NEW `SkillRepository.list_by_name` (`:760/:726/:356`); (d) the A/B router kept, its literal aliased to `SERVING_STATUSES` (`:199`); (e) `clone_on_miss_sync` / `_clone_missing_templates_sync` never RETURN a retired row (live sibling, else refuse, never re-clone) while `get_by_name` / `search_bm25` semantics stay untouched; (f) the include resolver reads innate-skills + `skill_bank` and project-file skills carry no lifecycle — N/A, pinned by test. A retired row with a live sibling now serves the **sibling** (real rows: `git-commit` gen0 `e724cc01` → gen2 `86e6ee2f`; `test-pack-execution` `357d3c12` → `f86a11ec`; `council` `0614b7aa` → `cceead6f`).

**Counters (house style — module-level lock-guarded totals + one structured log line + optional `attach_sink`; `daemon/constants.py` is sealed and untouched):**
- `skill_injection_deactivated_served_total` — the **tripwire**, armed at the serve/render boundary (`_format_injection` `:1738`, body refused fail-closed). Post-fix it MUST read 0.
- `skill_injection_deactivated_refused_total` — the near-miss counter at every refusing path (expected ~40/24h on the live corpus after promote).

**S2** prepares BOTH fixes as unapplied text: the GRANT path (a1 `skill-keeper`, a2 the dev/expert population) and the TRUTH path (every assertion of the opposite-of-shipped claim, with honest replacements). **S3** delivers 136 curate-or-delete candidates with a ruled basis and zero mutations. **S4** delivers per-family capture/use counts and 10 published metric-spine series names. **probes** settles P1 (DEFECT) and P2 (NO). **S5** diagnoses D1 and D2 with named owners and prepare-only patches.

## 3. What is UNTESTED

**Every module's own untested, plus the integration seams:**
1. **No live/frozen-binary run of the S1 fix** (STAGED only, per fence). The tripwire reading 0 is proven only in unit pins; a live production read requires a promote (the Emperor's ceremony).
2. **No post-fix DB observation.** The "sibling chosen" table is a SELECT census *prediction*, not an observed post-fix run. No DB write was made anywhere in this lane.
3. **`skill_injection_deactivated_refused_total` live value is unobserved** (~40/24h is a prediction from the census, not a measurement).
4. **S2 has no runtime test** (doc-only). The live effective `ab_sample_size` (code default 20 vs `config.yaml` 10) is **UNREAD** — the auth-gated API returned 302, so the diffs say "configured". The traffic projection if the dev teams were granted the flag is a named hypothesis, not a measurement.
5. **S3's `now-false = 0` is UNPROVEN BY DESIGN** — content falsity needs a curator body read against live code; read-only SELECT cannot supply it. Carried as an explicit UNKNOWN, never as a clean zero.
6. **S4's counts are a live snapshot**, not a time series; the blank-`task_message` cause is inferred, not observed (no refusal record exists); G2/G4/G5 counts are DB proxies (per-instance, upper bound, include tool-driven rows); capture attribution to a *gate path* is unknowable (no seam column).
7. **probes P1's proposed render guard is UNVERIFIED as an implementation**; no langgraph-side reader cross-check of the msgpack decode; no live daemon call or agent re-run — the double render is proven from checkpointed bytes + DB rows only; the 146 figure counts project-clones that render twice, NOT observed deliveries per instance.
8. **S5 is diagnosis + prepare-only:** no live daemon run, no live capture end-to-end, no promote; the 2026-09-01→2026-11-10 stop cause is UNKNOWN (observability born 2026-11-09 — probe named: read-only grep of the rotated daemon logs); the post-fix capturable population is UNKNOWN (needs the new counter); the historical 26 `project_skill_usage_records` rows are not backfilled (would need a DB write).
9. **INTEGRATION SEAM (mine):** the six modules were merged and gated on a synced tree (340 tests green — see §5), but the S1 code fix and the S5 prepare-only patch were **never exercised together** — S5's patch is deliberately NOT merged, so no interaction exists by construction; that is a design fact, not a tested one.
10. **The S1 fix's behaviour change on the explicit path** (a retired row whose only siblings are unresolved same-name A/B arms is now served via the deterministic A/B router) is unit-pinned, not live-observed.

## 4. Known risks

**Module risks:**
- **S1 behaviour change:** a retired row whose only siblings are unresolved same-name A/B arms is now served via the deterministic A/B router on the explicit path (the R1 shadow rule is deliberately NOT applied there — applying it would starve 26 live A/B groups of explicit traffic). `fe-ship-gate-tsc-vitest-vite` (`54debc61`) now resolves to arm `d9fa03fb` instead of the retired gen0 body.
- **S1:** a retired row with NO servable sibling now injects NOTHING (previously the dead body). 0 of the 5 live affected names hit this.
- **S1:** the auto-load prompt block path is closed too (clone service) — latent today (0 `auto_load=true` retired rows), so no expected production change; if a curator deactivates an auto-load skill with no live sibling it will now silently disappear from the block (logged WARNING).
- **S1 ADJACENT LEAK, NOT FIXED (out of brief, no FILES entry):** `skill_view` (`skill_store_service.view_skill`) returns the full body of a deactivated row by primary key. **Named for a follow-up lane.**
- **P1 is a THIRD duplication axis** beyond the 27 active-row families: `skill_bank` holds two `auto_load=true` `dev-strategy` templates for `agent_id=developer` (`2d2a6562`, `77d334d6`, identical content sha256 `4b1f79be`); `get_auto_load_by_agent` returns both and `_clone_missing_templates_sync` resolves each via `get_by_name(project_id,name,generation=0)`, which ignores `source_skill_bank_id` → the same row rendered twice. **Blast radius 9 (agent,skill) families × 2 templates = 73 project-clones = 146 duplicate renders**, reproduced on a second live instance. **Named separate owner: a sonic-lane follow-up** (the dedupe-by-id guard in `_clone_missing_templates_sync` is a 3-line change and is NOT taken here).
- **S3:** R4's "21 served to both variants" does **NOT** reproduce (best of six definitions = 18); "27 stranded pairs" is 26 real + 1 empty-string phantom cluster; two live serving hazards are FLAGGED, not quieted — `test-pack-execution b878a8a2` (`is_active=true`, 89 usage rows, live tip of the 3-gen `54debc61` family) and `pinned-clone f1f81682` (the store's single `(is_active=false, status='active')` desync row); a name-scoped basis silently UNDER-detects (`e487158e` is covered only via a name-crossing lineage edge).
- **S5:** D1-a/b supply the task's DISPATCH text, not the original user turn for a child instance (stated in the patch); the twin seam's blank-message gate must NOT be relaxed (`7ae063c4` junk-skill class); D2-c (selection-time + completion-time writers for `pf-` ids) is a cross-lane commission, not a patch.

**SECURITY — two leak records, both verified by the developer (counts only, values never printed):**
- **(a) s2 transcript leak** (coder-reported, anomaly `ff10330e`): an early `grep -nE "^SKILL_[A-Z_]*=" <live .env>` printed whole lines, exposing the live `SKILL_EVOLUTION_EMBEDDING_API_KEY` (sha256 prefix `d65dc60c8437769a`, len 164) into the s2 coder transcript. Verified: **0 files in all six module branches, 0 in the integration tip, 0 commits in the entire repo history** carry the value. Confined to ONE transcript.
- **(b) PRE-EXISTING live credential in the repo** (developer-filed, anomaly `6f7a6920`, critical, auth-permission): the live production DB password (`POSTGRES_PASSWORD`, role `ensemble` @ `10.44.0.2:5432` / `ensemble_prod`; sha256 prefix `8f4de5d2f2a08aa2`, len 29) is committed at BASE in 3 files — `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-t0607-results.md`, `.agents/tester/RESULTS/2026-09-22-job-completed-result-arm-final-head-intent5.md`, `.agents/tester/RESULTS/2026-09-29-supervision-detection-boot-gate.md` — plus 3 historical commits (`699657c4e`, `d59e8f840`, `901d96e5c`). The credential is **STILL LIVE** (authenticated as `ensemble@ensemble_prod` during verification). **Pre-existing, NOT introduced by this lane.** The s5 coder separately self-reported an `sed` that printed the same password into its transcript (anomaly `cc15b582`).
- **Recommended action (curator/leader, not this lane):** fold BOTH into the standing user-gated `deferred_key_rotation` item, and open a repo-hygiene lane for the history purge.

**Integration risks:** none — all six merges were conflict-free (disjoint file sets by construction); the `origin/latest` sync was overlap-free. The only ordering hazard is that S1 is foundational and was merged first, as briefed.

## 5. How to verify (commands a verifier runs on the MERGED tree)

```bash
cd /home/nea/ensemble-src-wt-skill-delivery-truth
git rev-parse HEAD                      # 4313e232a284d2b7942b7ae48d4b355fb3a7d9d1
git log --oneline 6b79cc900..HEAD       # 6 module merges + the origin/latest sync

# the S1 discriminating tests (the module's own gate)
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/test_skill_injection_servable_predicate.py \
  tests/unit/services/test_skill_injection_metrics.py -q
# -> 39 passed

# the developer's integration gate (run on the SYNCED merged tree, 2026-12-02)
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/test_skill_injection_servable_predicate.py \
  tests/unit/services/test_skill_injection_metrics.py \
  tests/unit/services/test_skill_injection_capability_gate.py \
  tests/services/test_skill_injection_step0.py \
  tests/services/test_skill_injection_budget.py \
  tests/services/test_instance_messaging_skill_injection.py \
  tests/services/test_skill_search_interval_messaging.py \
  tests/unit/test_project_skill_source_phase4_wiring.py -q
# -> 144 passed
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/repositories/test_skill_repository.py tests/unit/test_skill_clone_service.py \
  tests/unit/test_skill_bank_repository.py -q
# -> 196 passed     (TOTAL integration gate: 340 passed)
```

**Red-on-pre-fix proof (S1, from the coder, run on a detached `6b79cc900` worktree):** PRE-FIX **4 failed / 1 passed** — the explicit path rendered the `DEACTIVATED-BODY-MARKER`, served the dead body instead of the live sibling, ignored `status`, and advertised a dead name; the clone probe **2 failed** (returned the retired row). POST-FIX **5/5 and 2/2 passed**. MUTATION (`is_servable_skill → return True`) → **14 committed nodes red**; restored, sha verified, **37 green**. Probe files deleted, scratch worktree removed.

**Baseline noise audit:** the 41 failures in the coder's `-k skill` sweep reproduce **identically on the clean base commit** (identical FAILED sets, diff empty) — pre-existing (migration-on-SQLite, MagicMock config, roster drift), not this lane's.

**The origin/latest sync:** `git merge --no-ff origin/latest` (`4250b3849`) into the integration branch was conflict-free and brought the v0.32.5 bump + the pointer-alias remedy lane. **Skill-subsystem churn across `4bf02c122..4250b3849` = ZERO** (verified independently on every skill path), so the S1 anchors were never stale.

## 6. Bash-raises used

- **s3-curation-candidates: 1 × 900 s read-only SELECT census** (pre-authorized; spent on the recursive lineage-closure census).
- **All other modules: none.** s1, s2, s4, probes, s5 each reported no call exceeding 600 s; s4 and s5 explicitly did NOT consume the 900 s SELECT raise.
- **Developer merge machinery: none** — every merge, gate run and sync stayed well under 600 s.

## 7. Complexity self-assessment

**medium** (the §2.5 verdict, unchanged). Drivers: the S1 predicate touches one service plus its repository and clone sibling, with a discriminating test that required a red/green/mutation cycle against a detached base; the other five modules are analysis and committed docs over read-only DB. No handover was raised, and no user/Ari override was needed. The two security findings in §4 are **findings carried up**, not complexity drivers.

## 8. Appendix — the settled numbers and the UNKNOWN list

**Settled (each with surface + date):**
- **S1 affected usage rows:** **40 rows/24h** on `(is_active=false, status='inactive')` — 5 skills, all `agent_id='worker'` (the explicit `<meta>` path). The wider `status<>'active'` filter gives **59** (= 58 worker + 1 maintenancer), which also counts 13 `is_active=true,status='ab_testing'` rows the predicate correctly keeps servable. Narrow worker-only predicate: 42/42 now, 45/45 baseline, 2,909/2,934 all-time.
- **S1 selection path (file:line):** `instance_messaging.py:5061` → `skill_injection_service.inject_explicit_skill` → `skill_clone_service.clone_on_miss_sync:180` → `SkillRepository.get_by_name(project, name, generation=0)` (lifecycle-blind).
- **Store census (live PG `ensemble_prod`, 2026-12-02):** 947–948 rows; 81 `is_active=false`; 133 `status<>'active'`; union 134; crosstab (t,active) 813 · (t,ab_testing) 53 · (f,inactive) 79 · (f,ab_testing) 1 · (f,active) 1.
- **S3:** 136 candidates; basis **duplicate 4 / covered-by-surviving-row 53 / relocated-to-routed-home 5 / now-false 0 / none-of-the-four 74**; **RECLAIM UNION 62** (naive sum 69, 7 duplicate slots collapsed); reclaimable NOW **57**, DS-44-blocked **5**.
- **S3 stamp finding:** **NO verification column exists anywhere in the skill subsystem** (`information_schema` over 9 skill tables); `SkillUsageRecord.applied` mirrors `feedback_applied` (`repository.py:1478-1487`); `skills.total_applied` is gated on the same mirror (`skill_metrics_service.py:1455-1481`); no evolution/resolution writer stamps a skill row (`resolve_atomic` `repository.py:2391-2509` stamps the TEST row). **`verification_proven`: no 129 / no-stamp-exists 7 / yes 0 (yes is UNREACHABLE).**
- **S4:** capture **dead 92 days** (25 `skill_capture` jobs ever, last `2026-09-01T21:45:19Z`; 0 in 30d/7d/24h; 6 captured skills, 0 active, 0 uses) while the **evolution lane is alive** (26 jobs / 24 evolved skills in 7d). USE 14,428 rows / 21 families; 4,336 (30.1 %) auto_load; 1,226 (8.5 %) zero-shape; 3,029 (21.0 %) on flag≠true families ⇒ **a usage row is not an injection receipt**.
- **S4 structural vs behavioural zero:** CAPTURE **39 structural / 12 behavioural / 6 n/a**; USE — **every zero is behavioural** (36 of 57 families have zero usage rows = no exposure, not refusal).
- **S4 published series names:** `skill.family_capture.count{family,skill_injection,zero_class}` (+`.count_30d`, `.count_7d`, `.last_at`) · `skill.family_use.count{family,skill_injection,lane,zero_class}` (+`.applied_count`, `.feedback_count`) · `skill.family_capture.admission.count{family,skill_injection,cause,observable}` · `skill.family_capture.eligible.count{family,skill_injection,window,source}` · `skill.family.flag{skill_injection}`.
- **Flag census (57 live dirs):** **15 true / 19 false / 21 absent / 2 no-meta**; `custom_agent_configs = 0` ⇒ meta.json is the only live source. 15-vs-rest line (S2 §2.2): *"Of the 55 agent dirs carrying a meta.json, exactly 15 declare `skill_injection: true` — 11 distinct logical agents … — and 40 do not … the entire development and delivery population … and the skill-keeper itself are flag-off."*
- **S2 claim assertions:** **25** claim-carrying sites (17 prompt `agents/*` + 6 docs + 2 project-metadata rows); inventory 29 rows (21 prompt + 6 docs + 2 metadata); 4 prompt rows TRUE-as-written; 0 board rows (`wi-072cb3f7` already truthful).
- **S2 cost, one line each:** a1 (`skill-keeper`) — 1 dir, +200–2000 ms and ~3,300 tokens/turn, capture volume negligible (3 rows/7d); **fixes neither D1 nor D2 nor the A/B resolution**. a2 (dev/expert, 5 core + 4 extended) — +200–2000 ms and ~3,300 tokens (~12,600 at p90×2) per receiving agent per turn **on top of** the auto_load block they already pay.
- **S5 D1 = ADMISSION GATE:** `check_and_capture` refuses a blank `task_message` (`skill_evolution_service.py:2999-3000`); the message comes from `_extract_task_message_from_messages` (`job_queue_service.py:85-121`) = the FIRST `type='human'` row of the instance's OWN queue, and 100 % of live workload is child instances (the human turn lives on the parent queue). Evidence: `task_message` populated in **1 of 14,428** usage rows; **5,000 of 5,001** recent instances have no human row; **4,657** monthly candidates die on that one gate. All four of the front door's hypotheses **REFUTED** with evidence. Secondary E8b: `task_processor.py:1008` drops the pre-task human message; `job_queue_service.py:3838`'s `created_at` read always fails (`MessageQueue` has `enqueued_at`).
- **S5 D2 = SUCCESS-GATE (row-shape by construction) + MISSING selection-time writer:** `skill_tools.py:827-836` is the only writer of `project_skill_usage_records` and hard-codes `selected=False`/`applied=False`; `project_skill_file/repository.py:390-406` never mirrors `feedback_applied=True` onto `applied=True` (the DB lane does, `repository.py:1480-1487`). SELECTION and APPLICATION **REFUTED**. **Census correction: the 26 rows are FEEDBACK rows, not selections** — no selection-time writer exists. Defaults confirmed `enabled=True` (`config.py:6668-6678`), absent from live env ⇒ live by default.
- **S5 → S1 overlap: NONE** (`skill_injection_service.py:595` explicitly protects file skills; S1's delta is the deactivated counters only) ⇒ **nothing folded into S1**.
- **P1 = DEFECT** (see §4 for the blast radius and the named separate owner). **P2 = NO:** all-time 14,428 rows — worker 10,016 (69.4 %), **20 other agent types 4,412 (30.6 %)**; baseline 24h 244 rows — worker 162 (66.4 %), non-worker 82 (33.6 %) over 9 agent types; `agent_id` populated on every row (0 blank), and where the instance row survives it agrees **645/645**.
- **F3 attribution defect:** `skill_capture_observability.py:134`/`:139` are the **default args** of `emit_lane_anomaly` (`:760-761`) ⇒ **6/6 call sites pass no attribution ⇒ 100 % of daemon-side lane anomalies land on `skill-keeper`.**

**THE FOUR CORRECTIONS, passed on AS-FOUND (each contradicts a figure or premise this lane was handed):**
1. **"flag=false ⇒ can neither USE nor CAPTURE" is FALSE for USE.** The `auto_load` lane is explicitly **flag-independent** (`daemon/services/context_messages.py:2963-2969`); flag≠true families carry **3,029** usage rows (coder 1,188/1,193 auto_load; developer 731/736). TRUE for CAPTURE only (G3 refuses). So the structural-zero label applies to **capture only**.
2. **"21 served to both variants" does NOT reproduce — best of six definitions is 18.**
3. **"27 stranded pairs" is 26 real + 1 empty-string phantom cluster.**
4. **`now-false = 0` is UNPROVEN BY DESIGN** — carried as an explicit UNKNOWN, never as a clean zero.

**THE UNKNOWN LIST (a reader never has to ask which numbers are settled):**
- `now-false = 0` — unprovable read-only; needs a curator body read against live code.
- the "21 → 18" variant-count correction — the R4 figure does not reproduce under any of six definitions.
- the "27 = 26 + 1 phantom" correction — one cluster is an empty-string artefact.
- the flag-vs-USE correction — `auto_load` is flag-independent (`context_messages.py:2963-2969`).
- the 2026-09-01→2026-11-10 capture stop cause — unobservable (observability born 2026-11-09); probe named.
- the post-fix capturable population — needs the new counter.
- the live effective `ab_sample_size` — UNREAD (auth-gated API returned 302).
- the live value of `skill_injection_deactivated_refused_total` — unobserved until promote.
- P1's render guard as an implementation — UNVERIFIED.
- the historical 26 `project_skill_usage_records` rows — not backfilled (would need a DB write).
- **Two corrections to the review's own text:** the UUID cited in findings §2.2/§3 as an instance id is a **PROJECT** id; and `last_injected_skill_ids` is cleared **by design** at completion, so its absence is not evidence — the metrics surface keys by skill id and is **structurally blind to a double render**.

**Two further framing corrections from S2 (measured on prod, read-only):** SK-2's "A/B has NEVER selected a winner" is FALSE — 74 of 101 groups resolved **with** a `winner_skill_id`, only **2** on traffic evidence (`comparisons ≥ 10`), 78 of 101 accrued **zero** comparisons, 27 unresolved ⇒ the honest line is *"resolved on evidence 2 of 74 (2.7 %)"*. And "grant `skill-keeper` the flag ⇒ A/B ≥10 reachable" is OVERSTATED: comparisons bump only on the **receive** path (`skill_injection_service.py:1105-1112`) and `check_ab_test_resolution` has **no automatic caller** (`skill_triggers`: 13 rows, all `action=analyze`).
