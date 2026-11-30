# Tester Ceremony — tool-usage-metrics-p1 (ENSEMBLE-37 Phase 1, measurement slice)

- **Date:** 2026-11-21 (13:31–14:1x UTC)
- **Lane:** `feature/tool-usage-metrics-p1` · worktree `<worktree>`
- **HEAD at gate:** `0b02931b7` → plus tester notes-bundle commit **`2de461ef2`** (landed during the ceremony; see §Notes) · **base:** `0b5624dc9`
- **Gate authority:** phase5-plan.md G4–G7 + I1–I4; decisions.md D1–D26 + 9-row predicate ledger
- **Tester instance:** this tester; workers: preflight `da6aa238`, notes `bb2f4a04`, g4a `e442ea7e`, g5 `aee573f9`, i1 `baba7238`, g7 `bf1926fe`, i3 `a56db412`, scratch-pg `e71fe74a`, g4b `01dd064f`, g4c `9ba8fd78`, g6 `3d9941a1`, prered (see §Amendment)
- **Scratch evidence root:** `<scratch>` (all logs `.txt`)

## Scope Decision

Ceremony-scoped: G4–G7 + I1/I3 + scratch-PG leg + the 10-note bundle. No full-suite run — G1–G3 were implementer-run and green; the ceremony's legs cover the lane's blast radius (family pack, FE build/specs/e2e, runtime digest/seeder, manager.py proof, commit-set sweep, real-PG upsert). Tier doctrine: this is a promote-adjacent ceremony gate; each leg ran as its own pack/leg under the dual-layer timeout.

## Per-gate verdicts

| Gate | Verdict | Key evidence |
|---|---|---|
| **G4a** FE build + bundle + AOT | ✅ **PASS** | B4b lazy-only **188,230 ≤ 188,500** (margin 270 B; LR3/D24). B1 initial-total **5,911,812** vs frozen **5,911,220** → lane delta **+592 B** (within ±2,048; matches D25's recorded +592 exactly). `bundle-guard.js` exit 0 GREEN; component-style warning set **9/9 unchanged**; AOT dev build exit 0 (21s); `package.json` untouched (empty diff); baseline diff = ONLY the two ruled classes (LR3/LR4) + provenance annotation; baseline sha unchanged by measure/guard. Logs: `<scratch>{prod_build,measure,guard,dev_build,baseline_diff}.txt` |
| **G4b** FE spec set | ✅ **PASS** | **104/104** across exactly the 5 lane spec files (36+25+17+15+11), jest (house runner — no Karma target exists), 4.8s. `<scratch>` |
| **G4c** Playwright pixels + pre-existing legs | ✅ **PASS** | Pixels leg (`tool-usage-metrics-gate.spec.ts`, metrics-gate config, stubbed-API `ng serve` :14203): PASS; fresh-run geometry **byte-identical** to the committed ruled artifact; evidence JSON **UNMODIFIED** (no restore needed — spec console.logs only). `metrics-gate.spec.ts`: **PRISTINE-IDENTICAL** — exactly the 4 base-proven failing legs (3× login bounce via missing `/api/auth/me` stub; 1× D-3 redirect), same locators/modes/line-473 assertion as the 09:24Z baseline run; spec file untouched by the lane (empty diff base..HEAD). `<scratch>{pixels_leg,metrics_gate_leg}.txt` |
| **G5** digest determinism + seeder runtime | ✅ **PASS 29/29** | Both dialects (real SQLite + disposable PG :15574): (1) two digest runs byte-identical modulo `Generated at:` (17,055 B bodies); cross-dialect byte-identity too; (2) ≥3-tool tie → 230 fallback, order stable `tool_name` ASC both runs+dialects (committed `tool-weights.json` is `{}` — fallback IS the sanctioned join state); (3) sections `project_id` ASC incl. `__none__` placement pinned; (4) lines `agent_id` ASC incl. `unknown`; (5) score basis **calls_7d** proven by order-flip fixture. Seeder: seed-twice → ONE `source_configs` row, uuid5 id, `schedule='0 8 * * *'`; REAL `SourceRegistry.start_all()` registers+runs it (adapter RUNNING, DB row 'running'); D-5 tier matrix green end-to-end (env-false no-op; DB-row-false no-op; malformed ⇒ False; default ⇒ ON; opt-out leaves existing row untouched). Substitutions disclosed (no booted daemon; registry deps None at fire-time only; AUTOSTART_DELAY 60→1.5 TTQA). `<scratch>` |
| **G6** F24 family pack + numbers | ✅ **PASS 75/75** | `timeout 300 bash test/packs/tool_usage_family_unit_test.sh` → `75 passed, 1 warning in 5.07s`, **0 deselected** (confinement pin RE-ENABLED post notes-③). Direct import checks: VOCABULARY_VERSION **11**; closed vocab **67** (66+reserved 'other'); registered **63 ⊆ 67** (AST decorator sites); band **134 ≤ 160** (26 headroom); **29** verdicts, binding **19-of-29** (13 IN + 6 PARTIAL); measured total **625 ≤ 2000** (89+536, D18) under FROZEN_RELEASE_VERSIONS (freeze cardinality-faithful). Kill-switch matrix 7/7 in-pack (env explicit-0 OFF w/ global on; env garbage fails closed; managed default honors; global-gate suppression both tiers; DB-free read path; ledger-switch independence). Folding pins 3/3 (None→'other' no drift; raw out-of-set → registry folds + drift count; wired-but-gated). Collection-flag kill-switch (outside pack): 4/4 green targeted (`test_tool_usage_observation.py::TestKillSwitch`). Pin-coverage table captured (one gap, see §Flags). `<scratch>` |
| **G7** release-readiness dry sweep | ✅ **PASS-WITH-NOTES** | Porcelain = EXACTLY the 2 approver runtime-state files, both proven OUT of the merge set (`git log/diff base..HEAD` empty; tracking file untracked). 31 commits / 71 files all within phase ownership incl. exactly the D26-ruled artifacts (bundle-baseline.json: only threshold_B4b 185000→188500 + initial-total 5909018→5911220 + provenance annotation; pixels evidence + e2e spec). No stray `digests/`, no `.orig/.rej/-rescue-`, planning committed in-branch as `docs(...)`. `<scratch>` |
| **I1** manager.py 5-step proof | ✅ **PASS-WITH-DISCLOSURES** | Exactly **3 hunks** (+51/−0) mapped h1 model-registration / h2 flusher+kill-switch / h3 seeder-after-persona-seed (symbol anchor); mutually disjoint (gaps 67/18 lines). **Zero foreign touchers** of manager.py in the 44-commit origin/latest drift window (blob `cf4d1e1dc` identical base↔origin/latest). Shared-file sweep: graph.py + config.py file-level collisions, **zero region overlap** (gaps 1423/373 lines); other 4 clean. Upstream moved (+44) — DISCLOSED for giter finalize. `<scratch>` (17 logs) |
| **I3** door↔FE contract | ✅ **PASS-WITH-CONTRACT-FLAG** | Field NAMES byte-for-byte across plan↔router↔FE (summary/daily/agents[]); auth vocabulary consistent (503 AUTH_NOT_CONFIGURED / typed 503 tool_usage_unavailable / 403 SCOPE_INSUFFICIENT scopes maintenance:read\|metrics:read / 400 / 404 unknown_tool / 401); `__none__` + 'unknown' semantics consistent both ends (filter-not-boundary honored); FE ranking key `calls_7d`; router test 16/16 green. **ONE FLAG:** `tool_category` nullability — BE `string \| null` (frozen A4/§3.5: unmapped ⇒ null) vs FE model `string` (phase4-plan.md itself declares `string` — planning-internal inconsistency; FE implementer followed phase4). Runtime-benign (Angular renders null as empty). Per phase5 §5.4: FLAGGED, not patched. Recommendation: widen FE type to `string \| null` + nullability spec case (one-line) — pre-stage or fast-follow, leader's call. `<scratch>` |
| **Scratch-PG** dual-dialect upsert | ✅ **PASS 12/12** | Real PG (disposable cluster :15447, TCP createdb, name-fence, full teardown) + real SQLite: same-PK-in-one-batch → 1 row summed (2+5=7); across-batches accumulate (14); distinct-PK fan-out; `__none__`/`unknown` round-trip exact; NAMES-ONLY introspected (columns exactly the 6, PK 4-part, call_count BIGINT); mixed new+existing batch atomic. **Disclosed:** `upsert_batch()` returns rowcount **−1** on real PG (Core executemany) while the unit mock fabricates 1 — return-value contract unpinned; callers must not rely on it (POK `pg-executemany-rowcount-minus-one`). `<scratch>` |
| **Preflight** identity/ledger | ✅ (8/9) | HEAD/base/branch verified; venv pytest 9.0.2; bundle scripts present; baseline diff ruled-only; QUARANTINE: no active rows for lane files. Predicate ledger **8/9** — row 9 fails containment on the phase5 site (paraphrase; decisions.md D26 + phase4 §8 gate 7 match char-for-char). Body-wins: reported, not fixed. `<scratch>` |

## The 10-note bundle — dispositions (commit `2de461ef2`, `test: tester gate bundle — notes 1-9`)

| # | Note | Disposition |
|---|---|---|
| ① | source-GC marker hardening | **LANDED** — `SANCTIONED_LANE_MARKERS += "tool-usage"` (single token; `tool_usage`/`toolusage` variants NOT admitted). True guard scope is manager.py+constants.py: **3/3** hunks natively carry the marker (the "19/19" figure was stale — guard never inspected that span). Non-vacuity proven both directions. |
| ② | graph.py hunk-marker blind-spot note | **LANDED** — code note: hunk-marker check judges only manager.py/constants.py; a markerless graph.py hunk passes every pin (path-level allowlist only). Follow-up named. |
| ③ | LANE_BASE re-point + retire deselect | **LANDED** — `LANE_BASE = 0b5624dc9…`; PRE_EXISTING_DAEMON_OFFENDERS regenerated **mechanically** (108→12 commit-annotated rows) via NEW committed generator `scripts/gen_tool_usage_daemon_allowlist.py`; `--deselect` RETIRED from the pack. Discrimination proven: pin-visible offenders **157** (old base `644c2bfaa`) → **0** (true base); live mutation check (synthetic `daemon/zzz_foreign_probe_tum_p1.py`) reddens the pin, removal re-greens. Honest caveat recorded in-code: the recorded set is the lane's own tail (0 by construction); the pin's teeth are the forward direction. |
| ④ | F21/625 host-coupling re-pin | **LANDED (freeze, not defer)** — `FROZEN_RELEASE_VERSIONS` (10 names incl. the stray `rollback.lock.d.stale.swept-635423`) + `monkeypatch.setitem` + single-version-labelled-metric guard. Causal proof: unfrozen+synthetic HOME → 618≠625; frozen → 625 both HOMEs. D18 family semantics preserved (F21 still contributes exactly 10 series; host cardinality still pinned separately ≤32 w/ RESERVED). |
| ⑤ | prose 158→157 sweep | **LANDED as correction** — true offender count is **0** (157/158 were old-base numbers). Corrected all sites in lane test/pack prose incl. a false "158-row literal" → 108 (actual old size). PACKS.md registration prose flagged stale — refreshed by the tester (post-gate row update, same commit family as this report). |
| ⑥ | D-5 tier-semantics docs line | **LANDED** — `seed.py:102-105` (`_seeding_enabled`): "env → DB row → managed default; a malformed row ⇒ False". |
| ⑦ | seeder-return docstring caveat | **LANDED** — `seed.py:140-147`: returns PRE-update in-memory row; persisted row is truth; re-read via `get_source_config`. |
| ⑧ | 58-hunks-vs-13-paths clarification | **LANDED with corrected numbers** — daemon footprint is **39 hunks / 21 paths** (25/17 pin-visible; 14/4 under WIRING_ROOT). The review's 58/13 were FE-tree numbers (58 path-offending hunks; 13 FE paths) — recorded so the surfaces stop being cross-quoted. |
| ⑨ | dead uuid5 expression | **LANDED** — `seed.py:38` dead expression + comment deleted; grep-verified unreferenced; consumers unaffected; seed tests re-green (90 passed). |
| ⑩ | approver runtime-state sweep | **VERIFIED via G7** — both files proven out of the merge set (see G7 row); parked for giter choreography, untouched by the ceremony. |

Pack verification post-commit: `RESULT: PASS`, **75 passed / 0 deselected** (baseline was 74P+1D of 75 collected — the ceremony's "67/67+1D / expect 68/68" was stale registration prose; recounted, tidier growth legitimate).

## Pre-existing red — adjudication table (net-new = 0)

| Failure | Observed at HEAD? | Provenance | Verdict |
|---|---|---|---|
| `e2e/metrics-gate.spec.ts` — 4 failing legs | YES (G4c leg 2) | Base-proven baseline run 09:24Z byte-identical modes; spec untouched by lane (empty diff); D26 leader-recorded disclosure; FE-e2e-cleanup follow-up recorded by leader separately | **PRE-EXISTING (pristine-identical)** |
| `test_source_gc_repository.py::TestP11BootNoBehaviorChange::test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level` (58 FE path-offending hunks vs fixed base `858a85e31`) | YES (notes worker's verification run: 39P/1F) | Fixed-base pin (reddens on every branch since `858a85e31`); stash-verified identical at HEAD without notes edits; the ceremony's expected "source-GC 13 foreign base offenders" = the 13 FE paths composing the 58 hunks | **PRE-EXISTING** (base-side same-command confirmation in §Amendment) |
| `test_long_tool_nudge` | not exercised by any ceremony leg | In the ceremony's expected inherited set (documented base-proven) | **PRE-EXISTING** (confirmed in §Amendment) |
| planner `meta.json` allow-list (2 nodes) | not exercised by any ceremony leg | In the ceremony's expected inherited set | **PRE-EXISTING** (confirmed in §Amendment) |

**NET-NEW red across all ceremony legs: 0.** Quarantine: no active rows for lane files; nothing new to quarantine.

## Flags, disclosures, and follow-ups (all non-blocking; for the leader/giter)

1. 🟠 **I3 contract flag — `tool_category` nullability** (`string | null` BE per frozen A4 vs `string` FE model + phase4-plan). Flagged per §5.4, not patched. Recommended: option (a) widen FE type + nullability spec case. Leader's call pre-stage vs fast-follow.
2. 🟡 **Predicate ledger row 9**: phase5-plan.md site is a paraphrase (decisions.md D26 + phase4 §8 gate 7 match char-for-char). Planner should sync the phase5 wording at next planning touch.
3. 🟡 **G7 note**: `bundle-baseline.json` gained a non-numeric `baseline_bytes_provenance` annotation field beyond the literal two-field D26 grant — documentation-only, guard+spec green with it; disclosed for the approver.
4. 🟡 **Notes anomalies worth a tester ruling** (filed as follow-ups in code): FE marker vocabulary `("room","chat","tool","tab","expect")` is near-vacuous (8/29 lane FE hunks would fail a strict `tool-usage`-only check); the ANY-of marker carve-out lets hunks pass on courtesy cross-mentions ("decision" from plan prose).
5. 🟡 **Coverage gaps (nice-to-have pins)**: "63 ⊆ 67 registered-subset" has no dedicated pin (verified mechanically this gate); collection kill-switch tests live outside the registered family pack; router-side agents[] sub-shape + tool_category-null handling unpinned (FE side pins names).
6. 🟡 **`upsert_batch()` return value**: −1 rowcount on real PG (Core executemany); unit mock fabricates 1. Callers must not rely on it (POK recorded). Suggest docstring caveat or caller audit.
7. ℹ️ **I1 disclosures for giter finalize**: origin/latest +44 commits since base (fetch-verified at gate time); graph.py + config.py file-level collisions with zero region overlap; re-verify at merge (FINALIZE rule).
8. ℹ️ **Merge choreography (giter)**: park `.agents/approver/active.md` (M) + `.agents/approver/tool-usage-metrics-p1-tracking.md` (??) out of the merge; merge set = the lane's 71 files + `2de461ef2` (notes) + the tester docs(tester) commit (PACKS.md row + this RESULTS file).

## ensure.md Core (scoped to this ceremony)

- Changed packs PASS (family pack 75/75; FE specs 104/104; router 16/16; seed/optout/digest-root 90; source-GC 39P/1F pre-existing) — **PASS**
- `concurrency_atomic_unit_test`: not in this lane's blast radius (no concurrency-surface changes; manager.py additions are additive boot-phase wiring) — not run, scoped out; Release-Gate tier not triggered by this measurement-slice ceremony (G1–G3 implementer gates + this ceremony cover the change set).
- `dev.sh --timeout-graceful-shutdown 10` static check: untouched by lane (`git diff base..HEAD -- dev.sh` empty — G7 commit inventory carries no dev.sh change) — **PASS (inherited green)**.

## Verdict

# ✅ READY-FOR-STAGING

All owned gates green (G4a/b/c, G5, G6, G7, I1, I3-with-flag, scratch-PG); 10-note bundle landed as `2de461ef2`; net-new red = 0; the I3 nullability flag + ledger row-9 paraphrase are disclosed, leader-dispositionable, and non-blocking per the lane's own §5.4 doctrine. Staging/merge/push remain the giter's (post-verdict), Emperor owns the flip.

---
*§Amendment (base-side same-command provenance runs + final artifact verification) appended by the prered worker below.*

## §Amendment — base-side same-command provenance (prered worker, 2026-11-21)

Method: the pins shell out to `git`, so a `git archive` extraction is VACUOUS — a REAL detached worktree at base `0b5624dc9d57fe1c8ec49415382cacb2cbd55f25` was used. Both legs ran the SAME command with the SAME scrub (`env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u ENSEMBLE_DB_DSN -u OPENAI_API_KEY`), `PYTHONDONTWRITEBYTECODE=1`, `timeout 300`, `$WT/.venv/bin/pytest` (pytest 9.0.2). HEAD cwd = `$WT` @ `2de461ef2`; BASE cwd = `<scratch>` @ `0b5624dc9`. `import daemon` was verified to resolve to the respective tree at each cwd (`<scratch>` at BASE vs `<worktree>/daemon/__init__.py` at HEAD). Logs: `<scratch>{a,b,c}_{head,base}.txt`.

| # | Command (identical at both legs) | HEAD result | BASE result | Failing node id(s) | Failure-mode match | Verdict |
|---|---|---|---|---|---|---|
| a | `pytest tests/unit/repositories/test_source_gc_repository.py -q --tb=short` | `1 failed, 39 passed, 1 warning in 39.81s` (rc=1) | `1 failed, 39 passed, 1 warning in 38.56s` (rc=1) | `tests/unit/repositories/test_source_gc_repository.py::TestP11BootNoBehaviorChange::test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level` | YES — both `assert self._frontend_ui_offending_hunks(diff) == []`, "Left contains 58 more items", same first extra item `frontend/src/app/components/job-queue-indicator/job-queue-indicator.component.spec.ts` (assertion at :1335 HEAD vs :1278 BASE — the file grew 57 lines in-branch; assertion + 58-hunk payload identical) | **PRE-EXISTING** |
| b | `pytest <13 long_tool_nudge unit files> -q --tb=short` | `1 failed, 138 passed, 7 warnings in 18.13s` (rc=1) | `1 failed, 138 passed, 7 warnings in 19.55s` (rc=1) | `tests/unit/test_long_tool_nudge.py::TestU11NoticeStructure::test_length_within_1_5x_wedge_notice` | YES — both `assert 868 <= 861` at :607 (`len(notice) <= int(len(wedge) * 1.5)`), identical nudge/wedge strings | **PRE-EXISTING** |
| c | `pytest tests/unit/tools/test_instance_tools.py::TestRegistration::test_planner_and_tester_resolve_subtree_messages_via_registry tests/unit/tools/test_instance_tools.py::TestSubtreeStatusRegistration::test_leader_planner_tester_opt_in_via_production_seam -q --tb=short` | `2 failed, 1 warning in 0.68s` (rc=1) | `2 failed, 2 warnings in 1.22s` (rc=1) | `tests/unit/tools/test_instance_tools.py::TestRegistration::test_planner_and_tester_resolve_subtree_messages_via_registry` + `tests/unit/tools/test_instance_tools.py::TestSubtreeStatusRegistration::test_leader_planner_tester_opt_in_via_production_seam` | YES — both assert `"subtree_messages" in allow` / `"subtree_status" in allow` against `agents/planner/meta.json` (:4564 / :5450), identical 16-entry allow-list; BASE carries 1 extra `SyntaxWarning` (:309) — warning-only, no verdict impact | **PRE-EXISTING** |

Item (b) file list (13, identical at both legs): `tests/unit/test_long_tool_nudge.py`, `tests/unit/test_long_tool_nudge_config.py`, `tests/unit/test_long_tool_nudge_import_cycle.py`, and `tests/unit/services/test_long_tool_nudge_{belt,detector,hand_off,loop,observability,registry,resolve,secret_typed_args,threshold,wrapper}.py`. The dispatch-named path `tests/unit/services/test_long_tool_nudge.py` does not exist at HEAD or BASE; the family is split into these 13 files; the single inherited red lives in the family's root file.

Adjudication: all three items are RED at BASE on the SAME node id(s) with byte-identical failure modes ⇒ PRE-EXISTING confirmed for each. No GREEN-at-BASE / RED-at-HEAD item was found; no NET-NEW.

Worktree lifecycle: `git -C $WT worktree add --detach <scratch> 0b5624dc9` (added) → six same-command pytest legs → `git -C $WT worktree remove <scratch>` (removed) → `git -C $WT worktree prune` (pruned). Verified absent after teardown; `$WT` porcelain unchanged by the worktree ops. No pushes, merges, or source edits.

Amendment verdict: net-new = 0
