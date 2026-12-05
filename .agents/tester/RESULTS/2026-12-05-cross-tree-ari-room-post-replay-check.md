# Cross-Tree System Ari Room — POST-REPLAY FOCUSED CHECK (a)

**Date:** 2026-12-05 (UTC) · **Tester:** tester (test leader) + worker instances
**Lane:** worktree `/home/nea/ensemble-src-wt-xtree-ari-room` · branch `feature/cross-tree-ari-room`
**REFERENCE TREE (the only one that counts from here):** **HEAD `d8b749b61b5019dc3417ac60de40540e6e510ef5`**
= new base `9a08a2c10` (= `origin/latest`, v0.32.23 — **171 upstream commits** integrated since the old base `0f63e145d`)
+ nine lane commits replayed (`47f451c01 cd83d090c 511f86cd9 416362a0c 86144e798 36dec9cb6 c7245d0f1 a04a81f14 373973550`)
+ docs commit `d8b749b61` (plan set rev 12a + approval tracking).
The foreign commit `9652bab8c` is **gone**. The pre-replay gate's digests (`dd3ec08e0` / `e3c979219`) are **no longer the reference** — see `RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md` for the pre-replay evidence only.

**Exactly three files overlapped with upstream** (per the replay): `agents/.prompt-artifacts.sha256` (regenerated at the conflict; said to differ from `origin/latest` in exactly the three Ari rows), `agents/ari/tools_note.md` (auto-merged: our doctrine lines + upstream's edit), `.agents/tester/PACKS.md` (auto-merged).

> **STATUS: IN PROGRESS** — the four legs are running; every number below is as measured. Nothing here is provisional wording.

---

## 0. Preconditions I verified myself before dispatching (read-only)

| Precondition | Value |
|---|---|
| `git rev-parse HEAD` | `d8b749b61b5019dc3417ac60de40540e6e510ef5` |
| `git status --porcelain` | **EMPTY (0 lines)** — the tree is quiescent (the approver instrument + plan dir are now committed in `d8b749b61`) |
| commit chain | `d8b749b61` docs · `373973550` · `a04a81f14` · `c7245d0f1` · `36dec9cb6` · `86144e798` · `416362a0c` · `511f86cd9` · `cd83d090c` · `47f451c01` · `9a08a2c10` (`! New version 0.32.23`) |
| `git diff --name-only 9a08a2c10 HEAD -- . ':!.agents/shared/planning' ':!.agents/approver' \| wc -l` | **33** (= the 30 declared paths + the 3 re-stamp paths: the two room pack scripts + `.agents/tester/PACKS.md`) |
| `git diff --name-status origin/latest HEAD` | 11 added planning files + 1 added approver file + the lane's modifications/additions (rooms, Ari prompt surfaces, tests, packs) — consistent with the replay description |

---

## 1. Checks (leader's list) — status as the legs land

| # | Check | Verdict |
|---|---|---|
| 1 | Room suites + named proofs, SQLite AND PG: **PASS** — census **659 = 659** (a1a 122 + a1b 160 + 15 unpacked files 377 collected / 374 executed + 3 PG-deselected); **376/377 pass, 1 fail = the ledgered base-drift `test_ari_carries_the_category_as_the_trailing_entry`** (3/3 solo deterministic; test file + `agents/ari/meta.json` byte-identical across old base, new base AND HEAD; Active QUARANTINE row :154). Named-proof collections **10 / 4 / 10 / 5 / 6 / 1 / 3** exact; `-k cross_tree` 1P; `-k gc` 1P. **PG leg 3/3** on real `ensemble_dev` (fp `c5a09c45…`) with an **identical** public-schema census before/after (`chatrooms=0`, scratch schemas 0, `ari_room` rows 0, public tables 116). **No upstream drift**: 3 room files are NEW vs pre-replay and all are lane-added; upstream added zero room files; every room-surface file is byte-identical across bases. | **PASS** (1 ledgered base-red) |
| 6 | Both room packs still PASS their slicing proofs: a1a `OK (122 nodes collected, expected 122)` · 122 passed · 77.00 s · `RESULT: PASS`; a1b `OK (160 …, expected 160)` · 160 passed · 133.56 s · `RESULT: PASS`. PACKS.md rows 323/337 (auto-merged) still read 122 / 160 with consistent census text; script pins `:58 EXPECTED_NODES=122`, `:62 EXPECTED_NODES=160`. (Cosmetic, pre-existing: the pack scripts' per-file COMMENT blocks still say 17 / 21 — the measured census and pins are correct.) | **PASS** |
| 2 (G5.x) | Plan gates G5.x: **PASS on every lane-runnable gate except the base-inherited seal legs** — containment **33 = 33** at both END shas (re-based to `9a08a2c10`), leak EMPTY, B11 0; collections 10/4/10/5/6; `-k cross_tree` 1P; G5.3 removals EMPTY; G5.9c generator rc 0 (217) + pinpoint loop True; G5.11 all True + `-k gc` 1P. **G5.4/G5.9 seal legs still RED on the same 4 rows — base-attributable to the NEW base** (lane never touched them; upstream did not re-pin: last touches `eea92b0d9`, `d5cb6ea1d`, `bb9e893c2`, `4eeebb798`). Ari rows GREEN. | **PASS** (seal legs = base-inherited, non-blocking) |
| 2 (G1–G4) | Plan gates G1.x–G4.x: **41/41 lane-runnable PASS** (G1.5/G1.10 deleted — live-prod). G2.2 `ELIF TEXT IDENTICAL: True` · G2.3 `_room_readable IDENTICAL: True` · G2.4 helper 2 / spelled 0/0 · G2.9 95P · G2.12 helper sites 4, target=1/caller=0 · G3.6 17P · G3.8 `[]` both functions · G3.11 7×True + 1P · G4.3 all **6** negative controls flip · G4.5 `KNOWN_TOOL_NAMES == 272` (upstream did not move it; pin file diff EMPTY) · G4.6 48P · G4.9 82P. G2.8's manager.py conjunct is **vacuous** post-replay (`git diff HEAD` on a clean tree). | **PASS** |
| 3 | Byte-identity — **all FOUR booleans True**: REFUSAL MESSAGE BYTE-IDENTICAL and `_room_readable BYTE-IDENTICAL`, each vs the old base `0f63e145d` (as written) **and** vs the new base `9a08a2c10`. `git diff --stat 0f63e145d 9a08a2c10 -- daemon/repositories/room/membership.py daemon/repositories/room/repository.py` → **EMPTY**: upstream touched neither file, so the replay had nothing to merge there. | **PASS** |
| 4 | Seal integrity: **ALL PASS** — manifest **217** · `--check` rc **0** ("OK — 217 versioned artifact(s)") · workflow.md `d36bb90aa4e010c0e2b773310bb999a6e304d865cb871f5d71f606f9584af07a` seal==manifest==sha256 · rule.md `4831aeaea442cec793e06744d7da1488f96099c1cbc4e128b188c9386508319b` seal==manifest==sha256 · tools_note.md `81fedeb3…` manifest==bytes (0 seal rows) · `origin/latest..HEAD` manifest delta **exactly 3 Ari rows** · Ari duty block sha256 **`da18f1f9cf2ccda2c443e0edb5c76c13ec00c3368f8e284a65b61ae0091663e9`**, `cmp` IDENTICAL across HEAD / `373973550` / `e3c979219` / `dd3ec08e0` · upstream did **not** touch rule.md/workflow.md (`0f63e145d..9a08a2c10` EMPTY) | **PASS** |
| 5 | Merged `tools_note.md`: **PASS** — 17 stale needles ABSENT (`ZERO PER-TREE DOCTRINE … True`); fleet doctrine 2/1/1/4; upstream edit = **3 added lines, present in HEAD (count 1 each) and in `origin/latest` (count 1 each) — EQUAL**; `origin/latest..HEAD` diff = only the lane's rewording + guardrail lines, no upstream line removed. Prompt-section integrity at HEAD **17F/1918P** (same as pre-replay; 17-id set recorded) — "no worse than the new base" is settled by leg 7's dual-side comparison | **PASS** (base comparison in leg 7) |
| 6-detail | Both room packs — see row 6 (PASS) | 
| 7 | Regression sweep vs NEW base: **PASS (blast-radius scope) — NET-NEW = ∅**; whole-tree leg **running** (see 7-detail). Re-scoped leg: 28 files / **2611 nodes per leg** (HEAD 2584P/26F/1S · BASE 2484P/26F/1S); digest diff **common 24 · base-only 1 (gitless-BASE artefact: `test_persona_neutrality.py::test_the_guard_file_carries_no_literal_token`, `git grep` rc=128 in the archive) · head-only 1 = `tests/test_prompt_artifact_guards.py::TestWriteFileGuard::test_nested_workdir_dotdot_escape_attempt_refused` — 3/3 solo FAIL at HEAD, 3/3 solo PASS at BASE, deterministic; empty-diff proof over the test + `daemon/tools/filesystem.py` + `daemon/tools/prompt_artifacts.py` + `daemon/services/workspace_guard.py`; mechanism = LOCATION artefact (HEAD worktree is not a recognised temp dir ⇒ the conftest-pinned basetemp puts `tmp_path` inside the worktree ⇒ `WorkspaceGuard._is_in_temp_dir` False ⇒ the workdir-boundary check fires first). Five families: **F1 3=3 identical, F2 F=F, F3 F=F, F4 F=F, F5 17=17 identical set (HEAD ⊆ BASE — no worse)**. Scope: the whole-tree projection (31,936 nodes ≈ 115 min) was re-scoped by the worker against the 90-min advisory although my threshold for re-scope was >150 min — **the whole-tree dual-side leg has been dispatched as the owed follow-up** and is running. | **PASS in scope** · whole-tree pending |
| 8 | `git status --porcelain` EMPTY before and after every leg; no artifacts left in the worktree | **PASS so far** (P5/seal leg: EMPTY at start and end, scratch removed, nothing created in WT) |

### 2-detail — G5.x gate table (post-replay)

| Gate | Observed | Verdict |
|---|---|---|
| G5.5 containment (END=`d8b749b61` and END=`373973550`) | changed **33** = declared **33**; `comm -23` EMPTY; `comm -13` EMPTY; B11 `instance_ops.py` **0**; the two foreign-commit paths **ABSENT** | PASS |
| G5.1 / G5.7 / G5.8a / G5.8b collections | **10 / 10 / 5 / 6** | PASS |
| G5.2 `-k cross_tree` | 1 passed | PASS |
| G5.3 delivery pins | removals EMPTY (additions only) | PASS |
| G5.4 | static legs PASS (duty block intact); pytest leg: **1F** = `TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes` (base-inherited) | FAIL-on-tree, base-attributable |
| G5.9 | doctrine 1/1/2/4; per-tree 0/0/0; manifest 217; `-k seal` → `TestTheSealRePin` RED (base-inherited) | FAIL-on-tree, base-attributable |
| G5.9b | `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True`, 0 STALE | PASS |
| G5.9c | seal rows 1/1/0; generator rc 0 (217); `SEAL MAP AND MANIFEST AGREE: True` | PASS |
| G5.11 | all AST conjuncts True; `-k gc` 1 passed | PASS |
| G5.6 / G5.10 | operator-run — not executed | SKIPPED |

**The four stale seal rows at the new base (lane-untouched, upstream un-re-pinned):**

| Row | Seal baseline | Current | Upstream last touch |
|---|---|---|---|
| `daemon/sources/registry.py` | `6eb22336…` | `6b057791…` | `eea92b0d9` |
| `daemon/sources/adapters/discord/adapter.py` | `a9f3a711…` | `b89917fa…` | `d5cb6ea1d` |
| `daemon/constants.py` | `5ce5a419…` | `0a9c91bc…` | `bb9e893c2` |
| `agents/leader/rule.md` | `6a225b9f…` | `78eb31a6…` (moved upstream since the pre-replay `9ee75e1f…`) | `4eeebb798` |

`git diff --name-only 9a08a2c10 d8b749b61 -- <each row>` → **EMPTY**. Classification unchanged from the pre-replay gate: base-inherited, owned by seal/release, **non-blocking for this lane** (leader's ruling (3)).

### 5-detail — prompt-section integrity failing-id set at HEAD (17, verbatim)

```
test_no_bare_md_filename_tokens_in_prompts[tools_note.md1]
test_no_bare_md_filename_tokens_in_prompts[tools_note.md2]
test_no_bare_md_filename_tokens_in_prompts[workflow.md7]
test_no_bare_md_filename_tokens_in_prompts[tools_note.md7]
test_no_bare_md_filename_tokens_in_prompts[workflow.md9]
test_no_bare_md_filename_tokens_in_prompts[tools_note.md11]
test_no_bare_md_filename_tokens_in_prompts[workflow.md18]
test_no_bare_md_filename_tokens_in_prompts[rule.md19]
test_no_bare_md_filename_tokens_in_prompts[workflow.md19]
test_no_bare_md_filename_tokens_in_prompts[workflow.md27]
test_no_bare_md_filename_tokens_in_prompts[rule.md40]
test_no_bare_md_filename_tokens_in_prompts[workflow.md41]
test_no_bare_md_filename_tokens_in_prompts[tools_note.md37]
test_no_bare_md_filename_tokens_in_prompts[worktree-reclaim.md]
test_no_bare_md_filename_tokens_in_prompts[install-mermaid-cli.md]
test_odd_fence_count_fails[rule.md8]
test_odd_fence_count_fails[workflow.md8]
```
(all under `tests/unit/tools/test_prompt_section_reference_integrity.py`; the leg-7 worker compares this SET to the new base's set — the criterion is HEAD ⊆ BASE or identical.)

*(Sections filled in as each worker reports; final verdict + the staged-verification brief at the end.)*

### 7-note — process record for the whole-tree leg
The first regression worker delivered the blast-radius result, then **wedged on its revive** (`last_activity_at 07:18:01` = the revive itself; **zero** tool calls in the following 76 min — a genuine wedge, unlike the earlier watchdog false positive where the shard was provably consuming CPU). Terminated; a self-contained replacement (`pr-regression-2`, ensure-validation) was spawned. Its first dispatch was refused by `Manager is shutting down, cannot accept new messages` — **the ensemble daemon restarted mid-wave** (~08:3x) — and the retry succeeded. The whole-tree leg therefore ran on the replacement; this was the ONE re-dispatch allowed for the node.

---

## 2. Part A — the 33-path upstream-delta table (does the replay change the lane's content?)

`git diff --name-only 9a08a2c10 d8b749b61 -- . ':!.agents/shared/planning' ':!.agents/approver'` → **exactly 33 paths**.
For each: did *upstream* also touch it between the old base and the new base (`git diff --stat 0f63e145d 9a08a2c10 -- <path>`)?

| upstream delta | paths | note |
|---|---|---|
| **NON-EMPTY** | `.agents/tester/PACKS.md` (57 ins / 33 del) · `agents/.prompt-artifacts.sha256` (13 / 13) · `agents/ari/tools_note.md` (3 ins) | **exactly the three predicted overlaps — no fourth** |
| EMPTY | the other **30** lane paths | lane-exclusive against the new base |

⇒ The replay did not change the lane's substantive content: the 30 non-overlap paths are byte-identical to what was verified pre-replay, and the three overlaps are exactly the ones the seal/prompt gates covered (checks 4 and 5, all PASS).

## 3. Part B — whole-tree Tier-2 dual-side `tests/unit` (HEAD vs NEW BASE)

| Leg | Nodes | Wall | P / F / E / S / xf | Closure |
|---|---|---|---|---|
| HEAD `d8b749b61` | **31,936** | 2,202 s (36.7 min) | 31,553 / 235 / 35 / 112 / 1 | 31,936 = collected ✔ |
| BASE `9a08a2c10` (scoped archive) | **31,836** | 2,575 s (42.9 min) | 31,161 / 404 / 56 / 214 / 1 | 31,836 = collected ✔ |

Gate wall ≈ **98 min** (incl. 2 collection runs + 15.6 min adjudication) — **inside the 150-min budget; nothing truncated.**
Collection proof: delta = **102 head-only / 2 base-only**, every one inside a lane-modified or lane-added test file (`test_room_system_room_global.py` 49 A · `test_room_membership.py` 16 · `test_spawn_room_join.py` 13 · `test_room_default_system_room.py` 8 A · `test_room_system_room_index_guard.py` 7 A · `test_room_delivery.py` 5 · `test_room_migration_runner_execution.py` 3 · `test_room_repository.py` 1 · `test_instance_auto_join.py` 1 base-only). **Zero unexplained differences.**
Digest (house comparator `sweep_digest_verdict.sh`): BASE 460 unique / HEAD 270 unique → **common 253 · base-only 207 · head-only 17**.

**The 17 head-only ids — every one adjudicated by execution (3× solo, both legs):**
- **14 → HEAD = PPP / BASE = PPP = FLAKY** (shard-context; `test_slash_commands_router` ×5, `test_hide_kb_instances` ×4, `test_work_router`, `test_loop_repairer`, `test_mcp_init_guard`, `test_upgrade_journal::TestExecutorSpawn`, `test_source_gc_repository` span-pin).
- **3 → HEAD = FFF / BASE = PPP — all BASE-side artefacts, each proven:**
  1. `test_snapshot_class_byte_fidelity::test_hashes_file_count_matches_directory_entries` — **plugins-excluded** (BASE *skipped* it; `plugins/opendesign/` absent from the archive). The HEAD red is "manifest must carry 29 entries … got 38" ⇒ the shipped `HASHES.sha256` is **one entry stale in the NEW BASE** — lane-independent (`plugins/` is not a lane path).
  2. `test_source_gc_repository::test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level` — **gitless**: BASE's empty diff makes it vacuously clean. Proof: the test's own `_frontend_ui_offending_hunks` over `858a85e31..{ref}` yields **85 offending hunks identically at `9a08a2c10` and `d8b749b61`** (diff bytes byte-identical, 474,173) ⇒ the drift is **upstream**; the lane adds **zero** hunks.
  3. `test_nest_report_rest_route::TestAM1TheRouteSetPin::test_the_metrics_router_source_is_untouched_by_this_lane` — **gitless** (`git diff --name-only 22c144000 -- daemon/routers/metrics.py`); that file changed between `22c144000` and **9a08a2c10** (pre-existing at the new base) and the lane never touches it.
- **207 base-only ids — classified by mechanism** (all base-side ⇒ cannot be net-new): `.agents`-excluded **98** (largest: the `allowlists.json` family) · gitless **34** · plugins-excluded **28** · async-teardown cascade **13** · `/var/tmp` location-artefact **4** · non-node-id log lines **12** · manual **30**.

**⇒ NET-NEW = ∅** (whole-tree scope, both legs).

**The known location artefact resolved.** `tests/test_prompt_artifact_guards.py::…test_nested_workdir_dotdot_escape_attempt_refused` is **outside `tests/unit`** (0 hits in both collections ⇒ absent from both digests by scope) and its outcome is set by **where the basetemp lies**, not by tree or lane: HEAD/`/var/tmp` → PASS · BASE/`/var/tmp` → PASS · HEAD/non-temp → FAIL · BASE/non-temp → FAIL (`WorkspaceGuard._is_in_temp_dir` includes `/var/tmp`). Empty-diff proof over the test + `daemon/tools/filesystem.py` + `daemon/services/workspace_guard.py` + `agents/ari/meta.json`.

**Five families — identical sets on both legs:** F1a F=F · F1b 1F/1P (same id) · F1c 1F/4P (same id) → **3 = 3** · F2 F=F · F3 F=F · F4 F=F · F5 **17 failing ids, byte-identical set**.

**Hygiene:** HEAD first = last (`d8b749b61…`); `git status --porcelain` **0 lines** before, between and after both legs; base extraction removed (TMPM/BASE both absent afterwards); `daemon.__file__` proven inside $WT (HEAD) and inside $BASE (BASE, re-proved after the leg); one venv, nothing pip-installed; artifacts created by the run named and removed (1 `.pyc` + 2 dead-pid pytest scratch sessions); pre-existing gitignored append-only files noted, not touched.

---

## 4. FINAL VERDICT — POST-REPLAY CHECK (a)

| # | Check | Verdict |
|---|---|---|
| 1 | Room suites + named proofs, SQLite + PG | **PASS** (659 = 659; 376/377; the 1 red is the ledgered base-drift; PG 3/3 with an identical census) |
| 2 | Plan lane-runnable gates (49 across G1–G5) | **PASS** — 47 PASS · **2 FAIL-on-tree, base-inherited** (G5.4/G5.9 seal legs; the same 4 stale rows, upstream did not re-pin) |
| 3 | Byte-identity (G2.2, G2.3, §5 ×2 bases) | **PASS — 4/4 True** (upstream touched neither membership.py nor repository.py) |
| 4 | Seal integrity | **PASS** (217 rows; `--check` rc 0; both pinpoint digests equal; tools_note manifest == bytes; duty block byte-identical) |
| 5 | Merged `tools_note.md` | **PASS** (17 needles absent; upstream edit present, counts equal to `origin/latest`; no upstream line removed) |
| 6 | Room packs' slicing proofs | **PASS** (122/122 · 160/160, proofs OK) |
| 7 | Regression vs NEW base | **PASS — NET-NEW = ∅** (whole-tree: 31,936 vs 31,836 nodes; all 17 head-only ids adjudicated; 5 families identical) |
| 8 | Porcelain / artifacts | **PASS** (EMPTY before, between and after every leg; base extraction removed; artifacts named) |

### **OVERALL: PASS — the replayed tree `d8b749b61` is verified equivalent to the pre-replay tree, and the lane remains clean against the new base `9a08a2c10`.**

**What the replay actually changed:** exactly **three** files (manifest regenerated at the conflict, `tools_note.md` auto-merged, `PACKS.md` auto-merged) — all three verified by the seal/prompt gates; the lane's other **30** paths are byte-identical to the pre-replay verification, and upstream touched **neither** room file nor either byte-identity target.

## 5. Brief for the STAGED verification (b) — carry this forward

- **Reference tree:** `d8b749b61b5019dc3417ac60de40540e6e510ef5` on `feature/cross-tree-ari-room`; base for every attribution is `9a08a2c10` (NOT `0f63e145d`).
- **Containment:** 33 changed paths (30 declared + 3 re-stamp paths) — `comm -23` leak **EMPTY**, `comm -13` **EMPTY**, `daemon/tools/instance_ops.py` **0**.
- **Gates:** 49 lane-runnable, all green except the 2 base-inherited seal legs; G1.5/G1.10/G5.6/G5.10 remain operator/front-door.
- **Seal:** manifest 217 · `--check` rc 0 · `agents/ari/workflow.md` `d36bb90aa4e010c0…` and `agents/ari/rule.md` `4831aeaea442cec7…` seal==manifest==sha256 · `agents/ari/tools_note.md` `81fedeb3…` manifest==bytes · duty block `da18f1f9cf2ccda2…`.
- **Known base reds to expect (do NOT chase):** the 4 stale seal rows (seal/release-owned) · F2 ari trailing entry (QUARANTINE row) · F3 persona-lore · F4 context-messages line count · F5 prompt-section 17-id set · `test_snapshot_class_byte_fidelity` (plugins-excluded; the new base's `HASHES.sha256` is one entry stale) · `test_source_gc_repository` frontend-drift (upstream, 85 hunks identical on both sides) · the nest_report gitless pin.
- **Harness (§8.6) — the traps this cycle paid for:** `PYTEST_BASETEMP` is NOT pytest-native — the repo's effective mechanism is `ENSEMBLE_PYTEST_SCRATCH_ROOT` (`conftest.py:50`); exactly ONE `-q` (a second collapses to `-qq`); event-stream probes are status-code-only with a per-probe bound and `flush=True`; one tool call per shard (a mega-call looks like a wedged worker); the base archive must include EVERY top-level entry except the mandated exclusions (omitting `plugins-convention/` fabricated 282 reds); a gitless BASE makes git-shelling tests vacuous; only git-visible state is a trustworthy "pristine tree" witness in a shared worktree.
