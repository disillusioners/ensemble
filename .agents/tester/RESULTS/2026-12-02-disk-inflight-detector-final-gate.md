# Final Gate — Disk In-Flight Detector (Phase 1, disk-safety commission)

**Date:** 2026-12-02 · **Tester:** ensemble Tester (test leader) · **Status artifact:** UNTRACKED, not committed (written by the test leader into the worktree's `.agents/tester/RESULTS/`)

## VERDICT: PASS-WITH-NOTES — scoped to tip `12caf8d3c4090ec8d061c5239295710896d5ad07`

**The lane satisfies the merge gate.** Every substantive gate item re-derives clean. The notes are commission-side premise errors, coverage-honesty caveats, and ledger corrections — none is a lane defect that blocks merge.

| | |
|---|---|
| Worktree | `/home/nea/ensemble-src-wt-disk-inflight-detector` · branch `feature/disk-inflight-detector` |
| Tip | `12caf8d3c4090ec8d061c5239295710896d5ad07` (== claimed; tree CLEAN; 11 commits over base `33e27d441`) |
| Landing commit | `731b700e50f8bf811b9a49fa6e6b525d0b078a75` |
| Detector | `scripts/maintenance/disk_inflight_detector.py` — blob sha256 `a7b0f7e98acdffceccda2881a2a48262f6d36b335a402e694fddf7108c9c7e9d` (== claimed; re-hashed independently by 5 workers) |
| Method | 9 independent verification slices, re-deriving from source/execution — nothing taken from the developer's report on trust. Mutations in `/tmp` copies only; worktree read-only throughout; prod DB never contacted; live install untouched. |

---

## §1 THE HEADLINE — 13/13 mutation receipts independently RE-RUN: all CONFIRMED

The coder's receipts were validated only by logic review; nobody had re-run a mutant. Every one has now been applied in a `/tmp` copy, **proved applied by diff**, observed to turn its cited node **RED**, restored **byte-identical** (`a7b0f7e9…`), observed **GREEN**, and shown to leave the **sibling leg GREEN**.

| # | Receipt | Mutant (applied-proof) | Cited node RED | Sibling GREEN | Verdict |
|---|---|---|---|---|---|
| 1 | `deleted_at` rule | F1 revert — tombstone holds the row regardless of owner | `test_a_soft_deleted_row_whose_owner_is_still_live_holds_the_gate` `:639 assert False is True` | `…soft_deleted_queued_job_never_holds…` + `…bound_instance_row_is_absent…` (2 passed) | **CONFIRMED** |
| 2 | owner binding | pre-amendment rule restored at the (B) leg | `test_a_queued_job_whose_owner_is_dead_is_not_in_flight` `:675 assert True is False` | `test_a_genuinely_live_lane_still_holds_the_gate` | **CONFIRMED** ⚠︎ mutant reconstructed (no recipe in the commit body) |
| 3 | fail-closed UNKNOWN | one token `True`→`False` on the (B)-leg UNKNOWN return | `test_liveness_unknown_fails_closed_and_holds_the_gate` `:718 assert False is True` | `…no_instance_row_is_dead` + `…owner_probe_error_holds…` | **CONFIRMED** ⚠︎ mutant reconstructed |
| 4 | paused exemption | A1 arm removed (`if status == INSTANCE_STATUS_PAUSED`) | `test_a_paused_owner_past_the_idle_grace_still_holds_the_gate` `:953 assert …warning is None` | A3 + A2 arms (2 passed) | **CONFIRMED** |
| 5 | running-frozen branch | A2 arm disabled (`INSTANCE_STATUS_RUNNING` → `"MUTANT_A2_ARM_DISABLED"`) | `test_a_running_owner_with_a_frozen_stamp_past_the_grace_is_not_in_flight` `:1166 assert True is False` | A3 + A1 (2 passed) | **CONFIRMED** |
| 6 | stale idle/waiting_children | `:1120` `OWNER_UNKNOWN,` → `OWNER_DEAD,` | `test_a_stale_waiting_children_or_idle_owner_holds_the_gate` `:1193 assert live is True` | `…running_owner_with_a_frozen_stamp…` | **CONFIRMED** |
| 7 | T1 inverted **and** T1 removed (2 applications) | `:2646` `!=` → `==`; then the whole 6-line `current_database()` mismatch block deleted | `assert code == 2` → `E assert 0 == 2` both times (mismatched adapter let through: `"db_target": "fixture_db"`) | both pre-connect fence tests, both times | **CONFIRMED** |
| 8 | F1 reorder | tombstone-FIRST insert before the owner probe (`1161a1162,1163`) | `test_a_soft_deleted_row_whose_owner_is_still_live_holds_the_gate` `:639` | `test_a_soft_deleted_queued_job_never_holds_the_gate` | **CONFIRMED** |
| 9 | F2 | leg-B `OWNER_ABSENT` return `True,`→`False,` (`@@ -1255,7 +1255,7 @@`) | `:855 assert False is True` ("…must HOLD the gate") | `…no_instance_row_is_dead` | **CONFIRMED** |
| 10 | F3 gate | deleted `classify()`'s first `if not liveness.live: return …` | `:3326 assert True is False` — `Detection(…, kind='disk', live=True)` (a **dead row resurrected**) | `test_classify_excludes_a_non_cleanup_typed_token_directly` | **CONFIRMED** |
| 11 | N2 ABSENT arm | tombstone arm `(OWNER_LIVE, OWNER_UNKNOWN)` → `(+OWNER_ABSENT)` (count asserted == 1) | `:600 assert True is False` | NONE-arm `test_a_soft_deleted_queued_job_never_holds_the_gate` | **CONFIRMED** |
| 12 | pause clause (project) | deleted the whole `if row.project_paused:` hold block (12 lines; `is None` arm untouched) | `:1046` leg (1) `assert False is True` — reason `aged 2760s > 2700s` = the exact false-negative the clause closes | queue-level focused node | **CONFIRMED** |
| 13 | queue-level arm | deleted the `if row.queue_paused:` True-arm inside `if row.queue_id is not None:` | `:1136 assert False is True` — reason `aged 46800s > 2700s` | scratch guard test (see note) | **CONFIRMED** |

**Baselines:** the full 148-node file `148 passed in 17.17 s` rc=0 (0 deselected / 0 skipped); every cited+sibling slice GREEN before mutating; every fence exited 0 (never 97); `daemon.__file__` resolved under each `/tmp` copy.

**Receipt-quality notes (carried into the verdict):**
- **No receipt document exists in the repo** — the 13 receipts live only in commit bodies (`3bf4455b4`, `d08bf992d`, `d207f44c`, `2e30246dc`, `d9e75554a`, `731b700e5`). For **#2 and #3 the body names the rule but no mutation recipe**, so those two mutants are the verifier's *reconstruction*; their cited nodes are confirmed sensitive, but the coder's exact diffs for those two remain unverified.
- **Collateral sweep (full 148-node file under each mutant):** R1 `1 failed/147` (selective) · R2 `10 failed/138` — **not selective**: the owner-binding arm sits above every non-terminal sub-arm, so restoring the pre-amendment rule collapses the whole (B) leg (all same rule; targetedness rests on the live leg staying GREEN) · R3 `2 failed` (same UNKNOWN branch) · R4 `1 failed/147` (selective) · R5 `2 failed` (the 13-hour blueprinter shape — the same running+frozen rule in 4 vocabularies). No receipt is a blanket breakage; **#2's discriminating power is narrower than the coder's log implies.**
- **#13's discriminating pair** sits *after* the failing leg inside the cited test, so pytest aborts before reaching it; it was proven with a **scratch guard test written in the `/tmp` copy only** (removed after; never in the worktree) — mutant byte-verified (`deee9fee89c810c5` ≠ pristine) → `2 passed`; pristine → `2 passed`. A legitimate substitute, but a different artifact than the receipt's own test.
- **Blob-pin leg** `test_pinned_blob_is_the_blob_head_actually_runs` is RED even under pristine in a `.git`-less copy (it shells `git show HEAD:<detector>` → rc=128); excluded from every pair as pre-instructed.

---

## §2 THE PREDICATE — CONFIRMED from source, with two literal corrections

Re-derived decision table (detector @ HEAD): owner probe `_owner_liveness` called **1162–1164** (probed FIRST) · tombstone gate **1181** (owner-gated: LIVE/UNKNOWN ⇒ IN FLIGHT 1183–1197; DEAD/ABSENT/NONE ⇒ cleared 1198–1203) · leg A **1205–1225** (`done`/`dead`: NONE→cleared 1211, LIVE→IN FLIGHT 1213, UNKNOWN→cleared+warning 1219, DEAD/ABSENT→cleared 1225) · leg B **1229–1263** (LIVE→IN FLIGHT 1229, UNKNOWN→IN FLIGHT+warning 1231, DEAD→cleared 1240, ABSENT→IN FLIGHT+warning 1243) · husk/pause block **1265–1365** (`DEFAULT_NEVER_STARTED_MAX_AGE_S = 45*60`, :541) · final fall-through **1386–1390**.

- ✅ **seven-arm predicate as claimed.**
- ✅ **`detector.py:1332` is verbatim `if row.queue_id is not None:`**; the FK-orphan HOLD (`queue_paused is None` ⇒ True+warning) sits INSIDE it at **1345–1356**; the no-queue case falls through to the ceiling and returns cleared at **1358–1365**.
- ✅ **`queue_id is None` ⇒ INAPPLICABLE, not unreadable** — encoded at 897–901 / 1323–1328 / 142–149, pinned by tests 1071–1086; **no permanent lock** (a row neither queued nor paused clears via the 45-min ceiling). Inverse confirmed: paused rows hold with **no age bound** — intended per docstring :127; escapes = cancel ⇒ `done` ⇒ leg A cleared, soft-delete ⇒ tombstone arm cleared.
- ⚠️ **correction to the commission's claim:** only the **psycopg** adapter maps by index (13=`p.job_queue_paused`, 14=`j.queue_id`, 15=`q.is_paused`, consumed 2194–2196). The **psql adapter maps by aliased NAME** (2053–2055); no index constants exist anywhere in the file. Ordinals agree across both (11=`i.status`, 12=`i.last_activity_at`), so the behaviour claim holds — only the "index maps" framing is wrong for psql.
- ✅ **variants (e)/(f) unmasked** — both reach the owner-frozen arm (13 h stamp → `OWNER_DEAD` → leg-B cleared); no newer arm can pre-empt them (no tombstone; `active`/`processing` skip leg A; owner DEAD so pause/husk arms are unreachable).
- ✅ **capture queries NOT widened** — `dump_rows` byte-identical base↔HEAD in both adapters; the only SQL widening is 3 pause/queue columns in the *scope* queries (psql 2017–2018/2021, psycopg 2168/2172).
- ⚠️ **leg A "unchanged" — REFUTED as byte-identical, CONFIRMED as outcome-equivalent + one deliberate tested delta:** a terminal job row whose owner is long-`paused` now **HOLDS** the claim (HEAD test 957–969, "THE DISCRIMINATING LEG"), where base cleared it. Pinned deliberately; the operative form ("IN FLIGHT iff owner LIVE") matches HEAD exactly.

---

## §3 THE TWO ENVELOPE BINDINGS — CONFIRMED

- ✅ **`extract_kind_token` byte-unchanged vs `33e27d441`:** extracted from both revisions, `diff` clean, `sha256sum` = `900301c1e1632119ac38c219f4f5c048f3977aba7581118eb53b6fb2b5835dd6` **both sides** (even the docstring). Detector diff grep for `re.fullmatch` → **0 hits**; the other two `re.fullmatch` sites (base 1397/1403 → HEAD 1897/1903) also absent from the diff. **The live schedule row can be repointed at the contract that ships.**
- ✅ **cross-kind policy write-down present immediately above the gate** (2703–2711) and the comprehension (2712–2716) filters on `detection.live and detection.kind` — **NO kind equality filter**. Write-down and code agree.

---

## §4 THE SIX-WAY PIN — CONFIRMED

`ENSEMBLE_PINNED_COMMIT_SHA=731b700e50f8bf811b9a49fa6e6b525d0b078a75` (sh:39) · `ENSEMBLE_PINNED_BLOB_SHA256=a7b0f7e9…` (sh:40) · test `PINNED_SHA`/`PINNED_BLOB` (test:59-60) · sha256(`HEAD:<detector>`) · sha256(`731b700e5:<detector>`) · sha256(worktree file) — **all equal `a7b0f7e9…`**.
- The **commit pin deliberately targets the landing commit `731b700e5`, not HEAD** — sanctioned by the test's own ancestor assertion (test:654-658 `git merge-base --is-ancestor`) and safe because later commits touched only wrapper + wrapper-test, so blob@landing == blob@HEAD.
- **Wrapper diff vs base = one hunk, exactly the two `:=` pin lines.** Nothing else.
- **Detector diff token sweep:** `re.fullmatch` / `args.now` / `check_fence` / `FenceRefused` / `allow_db` / `current_database` → **0 hits each**. Stat: +604/−74.

---

## §5 THE DOCSTRING DIFF — RESOLVED: the commission's premise is false in all three components

Per-commit AST classification of all 11 commits (docstrings stripped): **five change executable code** — `d08bf992d` 263+/73−, `d207f44c` 105+/9−, `3bf4455b` 139+/56−, `d9e75554` 81+/10−, `731b700e5` 139+/49−; the other six **do not touch the detector at all** (four pin re-points + `2e30246d` test/pack prose). **Docstring-only commits: ZERO.** Whole-file AST base↔HEAD: **NOT EQUAL**.

- **(α) `extract_kind_token`'s docstring** (:663–672) is **byte-identical to base** — it already teaches the bare final-line form and that any other placement **"DOES NOT COUNT"**, and it **predates the lane**; it never says "silently".
- **(β) the "SILENTLY NON-MATCHING" wording was added by this lane — as a `#` comment block** (`d08bf992d`, HEAD :610–:639; pickaxe-confirmed absent at base), inside a behaviour-change commit.
- **Repo-wide census: exactly ONE `def extract_kind_token` exists anywhere** (the detector, :663) — the "different file" reading is dead.
- Wrapper test diff = **94 changed lines of code** (pin constants, new `GIT_CHILD_ENV_ALLOWLIST` + `_git_child_env()`, `env=` on four git-child subprocess calls, new `test_the_git_children_inherit_no_secret_shaped_env`) — real env-hygiene hardening, not docs.
- **Corrected §5 (satisfiable, and it checks out):** the lane is a behaviour-change lane; the token-grammar teaching lives in (α) the unchanged docstring and (β) the lane-added comment block. Gate: (1) :610–:639 are comments with no executable content ✅, (2) the docstring is byte-identical to base ✅, (3) the executable changes in those commits are the intended d1/d2/T1/T4 liveness work ✅.

---

## §6 THE CENSUS AND THE SUITE — CONFIRMED

- `--collect-only -q`, both files, one invocation → **162 collected = 148 + 14** (`tests/unit/test_disk_inflight_detector.py` 148, `tests/unit/test_run_disk_inflight_detector_wrapper.py` 14). **0 deselected.** `pyproject.toml:105` = the `-m` addopts line, `:107` = `timeout = 30`, `:108` = `timeout_method = "thread"`.
- One fenced invocation (`timeout 300`, `--durations=10 -rEfs`, no `-x`) → **rc=0, 161 passed, 1 skipped, 14.42 s**. The skip is named by `-rs`: `test_run_disk_inflight_detector_wrapper.py:417` — *"opt-in DB leg: set ENSEMBLE_DETECTOR_E2E_DB_URL + … (default run reaches no DB)"*, receipt `'db': 'NOT reached (no DB leg ran)'`.
- **Slowest item 11.27 s** (`test_packs_md_row_count_matches_the_collect_only_census`) vs the **30 s** per-item budget → no breach.
- **AST duplicate-name check: 148 module-level defs / 148 unique; 14 / 14** — 162 defs == 162 collected == 161+1 executed. **No same-scope shadow, no dead body.**
- **Blast radius:** zero Tier-2 core-seam touches (`dev.sh`, `daemon/graph.py`, `manager.py`, `api.py`, `instance_messaging.py`, `task_processor.py`, `job_queue_service.py` all untouched). The lane touches exactly 6 files.

---

## §7 THE PSQL-TRANSPORT LEG — CONFIRMED, with honest reachability limits

- The DB leg is **one test**, `test_good_run_against_a_real_db_is_opt_in_and_fenced` (wrapper test :400). **Selection = runtime skip, NOT marker-deselection** (no `postgres`/`integration` marker; self-skips at :417 when the opt-in env is unset). Fence = refuse-before-connect `check_fence` (:1878) + post-connect `verify_database_name()` (`SELECT current_database()`, :2644-2649).
- **Against `ensemble_dev` ONLY**, fence ACTIVE (`--allow-db ensemble_dev`, never a prod name; `current_database()` re-verified; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`; mktemp HOME): without opt-in → `1 skipped`; **with opt-in → `1 passed in 1.21 s`**.
- **Per-adapter parity (psycopg 3.3.4 vs psql 16.15), identical fence, pinned `--now`:** `verify_database_name` → `ensemble_dev` both · scoped run payload identical · **real-row run (`--project-id 71931ae0…`): `scanned_rows=789`, payloads equal modulo `transport`/ephemeral `state_file`** · `list_rows` CandidateRow field set identical. Both RC=0.
- **Reachability, stated honestly:** all 789 real rows are `admission_state='done'` and all pause levels were False/False, so real-row exercise covered terminal classification + the False/False pause combination ONLY. The `None`/`True` pause arms, the owner-probe HOLD, and the new dual-level husk ceiling were **not reachable on any real `ensemble_dev` row** — their cross-adapter parity rests on payload equality + the shared `detect()` consuming identical adapter rows, not on per-arm real-row hits. No rows were created to force them.
- **FK/orphan evidence (read-only):** orphan count `queue_id NOT NULL ∧ no matching queue` → **0**; `is_paused` all False (10 queues); `job_queue_paused` all False (2 projects); NULL-`queue_id` rows: **1**, and it is terminal. ⇒ the `queue_paused is None` HOLD (:1345–1356) fired on **no current row**; the FK kills the orphan route, and NULL `queue_id` (one terminal row) is the only in-DB route. Safe-direction (HOLD), so no risk — but that arm's live coverage is structural, not data-driven.
- **Zero writes:** detector read-only by construction (`--no-state-write` everywhere; `state_status: "absent"`); probes used `SET TRANSACTION READ ONLY` + rollback; **nothing created, nothing to clean up.**

---

## §8 THE FIXTURE — CONFIRMED (one delta beyond the described wording)

- Tip `731b700e5` adds exactly **one key inside the existing `schema_notes` object** (`pause_state_not_captured_2026_12_01`) → *"schema_notes key only"* **confirmed**.
- The earlier `d08bf992d` carries the 1417bb79 reclassification in 3 hunks: `expected_in_flight: true → false`; owner COMPLETED `05:51:44Z` vs capture `06:19:03.922005Z` = **27 m 19.9 s before capture** (arithmetic re-checked); prior expectation preserved **verbatim** in `ground_truth_history` with rule + `superseded_by`.
- ⚠️ **One delta beyond the commission's wording:** those hunks *also* flip `expected_kind` **and** `kind` from `"disk"` to `null` on that row (the live kind token superseded by the owner-binding amendment; original retained in history). The fixture diff is one line wider than described.
- **Ground truth re-driven independently** (fresh import, harness replicated from the test, zero DB): 16 rows compared, **0 mismatches**, verdict = `30f1ca18, 3545faa6, be373df2` all `kind=reclaim`, 1417bb79 `expected False → in_verdict False`. **Ground truth matches the code's verdicts 16/16.**

---

## §9 THE RESIDUALS — adjudicated; none changes the merge decision

| # | Residual | Ruling | Merge impact |
|---|---|---|---|
| 1 | leg A: terminal row + unreadable owner clears | **PRE-EXISTING** — BASE cleared all three unreadable shapes identically (:828–834 absent, :853–861 unrecognized, :862–868 no-stamp); lane changed leg B only. Under-hold, likelihood LOW (a terminal job is never re-dispatched — repository.py:1971–1972) | NO |
| 2 | scheduler-down / backpressure still clear after 45 min | **AS-STATED on substance; the ledger's docstring cite is WRONG: `:157-161`, not `:131-137`**; "documented at the sweep site" is **OVERSTATED — no sweep site exists** | NO — deliberate, named trade |
| 3 | paused lane holds until terminated; re-spawn-failure row holds until DLQ/cancel | paused arm **AS-STATED** (human-bounded only); absent-owner arm **OVERSTATED** — a daemon-side bound exists (retry budget 3 → `RETRY` keeps it queued → `DEAD_LETTER` → `'dead'` ⇒ leg A cleared; minutes at the default, ≈4 days at the 100 cap) | NO |
| 4 | fixture capture carries no pause columns | **AS-STATED, under-specified**: not 3 columns — **7 arms are unreachable by replay** (husk-CLEAR, project-PAUSED, project-UNREADABLE, queue-PAUSED, queue-UNREADABLE, within-window, queue-INAPPLICABLE). Production unaffected (`list_rows` carries all three on both transports) | NO — coverage gap only |
| 5 | FK-orphan unreadable branch unreachable + one test uses `agent_id="admin"` | **OVERSTATED — the FK premise is FACTUALLY FALSE.** `job_queue_items.instance_id` carries **no** `foreign_key=` (`models.py:360`; migration declares `instance_id TEXT`, no REFERENCES — only `job_watchers`/`stored_watches` reference `instances`). The `OWNER_ABSENT` branch is **reachable, and reachable in practice** (`instance/repository.py:3393-3408` hard-deletes the instance row and never nulls `job_queue_items.instance_id` ⇒ dangling job row). The `admin` half is a benign fixture artifact (the detector never reads `agent_id` in `evaluate_liveness`/`_owner_liveness`; the test calls `evaluate_liveness` directly, bypassing the scope filter) | NO — it **strengthens** the lane: the F2 HOLD is live, load-bearing, safe-direction code. A reviewer who believed "unreachable" would sign off deleting it |
| 6 | `dump_rows` WHERE nests the non-terminal clause inside the project filter | **AS-STATED + pre-existing** (character-identical at BASE and HEAD), fixture-capture path only — the live `list_rows` is strict scope. Sharp edge the ledger misses: psql fails loudly (non-UUID → `ValueError`), while **psycopg (the default transport) binds `scope.project_id` with no `_is_uuid` guard** ⇒ `j.project_id = NULL` never true ⇒ the capture silently returns only the explicitly requested job_ids, missing every queued/active row including the aged husks | NO — pre-existing, fixture-path only |

**Load-bearing context:** *nothing consumes this verdict.* `git grep` over HEAD finds the detector only in `.agents/tester/PACKS.md`; the sibling lane's `disk_sweep_fence.sh` (1421 lines) greps **0 hits** for `inflight|detector|45|scheduler` — it is a per-candidate path-registration fence, a different mechanism; the wrapper only validates the pin and re-emits JSON. **Every under-hold above is latent** — the predicate should be judged on correctness, not live blast radius.

---

## MERGE GATE STATEMENT

**This lane satisfies the merge gate at tip `12caf8d3c4090ec8d061c5239295710896d5ad07`.** The predicate re-derives exactly as claimed (two description-level corrections, no behaviour defect); both envelope bindings hold (`extract_kind_token` byte-identical, cross-kind gate unfiltered); the six-way pin is exact and the wrapper diff is the two pin lines; the census reproduces 148+14=162 with 161 passed / 1 skipped and no shadowed test body; all 13 mutation receipts survive independent re-execution; the fixture ground truth matches the code's verdicts 16/16; the DB leg passes fenced against `ensemble_dev` with verdict-identical payloads on both adapters; and no residual changes the decision.

**Pre-merge actions (not gate failures):**
1. **Rebase onto the moved target** — `origin/latest = 77f40fd11`, `merge-base = 2a734280b`, `git rev-list --count origin/latest..HEAD` = **38**. All base comparisons in this report are against `33e27d441` as instructed and remain valid.
2. **Correct the ledger** (three items): residual 2's docstring cite is `:157-161`, not `:131-137`; residual 5's "unreachable" premise is false — the `OWNER_ABSENT` HOLD is **live code, do not remove it**; residual 3's absent-owner arm is daemon-bounded (retry → DLQ), not human-only.
3. **§5 should be rewritten** per the corrected form above — the commission's "documentation only / AST-identical" premise describes nothing in this lane.

**Recommended (non-blocking):** make mutation receipts machine-checkable (a lane file carrying the mutant patch + expected RED node + sibling), since today they exist only as commit-body prose and two of thirteen had to be reconstructed by the verifier.

---

## UNVERIFIABLE / LIMITS (stated plainly)

- **§1 #2 and #3:** the coder's exact mutant diffs are unverifiable (no recipe in the commit bodies); the verifier's reconstructions confirm the cited nodes' sensitivity, not the coder's specific diffs.
- **§1 #13:** the discriminating pair was proven with a scratch guard test in the `/tmp` copy (pytest aborts the cited test before reaching those legs), not with the receipt's own test.
- **§5:** the commission author's intent beyond the two candidate readings cannot be proven from this worktree; the resolution is evidence-based.
- **§7:** real-row hits for the paused-`True` and unreadable-`None` arms were not obtainable read-only from `ensemble_dev`'s current data (all False, 0 orphans, 1 terminal NULL-queue row); forcing them would have required creating/pausing dev rows, which was declined as riskier than the evidence value. The psql transport's non-JSON output path was not exercised against the real DB (output was valid JSON in both runs).
- **§9:** live-DB shapes (an actual `'processing'` instance status; a dangling `job_queue_items.instance_id`) are structurally possible per the schema but **unmeasured**; the detector's `UNOBSERVED_INSTANCE_STATES` census (:496-498) is a frozen 2026-12-01 snapshot.
- **Blob-pin leg:** environment-dependent (RED in any `.git`-less copy by design); never part of a discriminating pair.

## PROCESS / INFRA NOTES

- Two of the original 8 workers produced **zero evidence** (one hung 1h05m with 0 messages — terminated; one went to `error` with 0 messages) during an 11 GB RAM-pressure episode that also SIGKILLed one execution tree mid-restore (no evidence lost). Both slices were **re-dispatched exactly once** per the Fan-In Escape Valve and completed. Anomalies filed: `3713d1d0` (minor), `1b22ba5b` (major).
- **PACKS.md integrity:** the row exists (`PACKS.md` lines 192–201, `disk_inflight_detector_unit_test`), counts and invocation shape match. Two read-only hygiene deviations: the registered row scrubs fewer vars than the enforced fence (no `ENSEMBLE_AUTH_*`) and sets `ENSEMBLE_SELF_ENV=dev` instead of asserting it from the sourced `.env`; it names `<canonical-venv>` where the worktree's own 3.14.7 venv exists.
- **Worktree integrity:** read-only throughout — `HEAD` unchanged, `status --porcelain` empty at every slice's end, detector sha `a7b0f7e9…` at every check, `find -newermt` clean, no DB writes, no live-install contact, no process killed, no `git fetch --tags`, nothing committed. All mutation scratch lives in `/tmp` only.
