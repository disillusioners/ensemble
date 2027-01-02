# HANDOFF — board-quick-ref-ids (v0.33.19)

- **Commission:** board-quick-ref-ids — the Emperor's HIGH-priority ask (2027-01-02, board card `wi-10343a24`).
- **Lane:** sonic-developer `15e7952d-fdc8-4b10-9ddd-c8771012987e` · complexity verdict **MEDIUM** · STAGE-ONLY, NO PROMOTE.
- **Integration branch:** `integration/board-quick-ref-ids` · tip `4a85305dfc5591cd417aa8cf934d4c9de39ff019`.
- **origin/latest:** `4a85305dfc5591cd417aa8cf934d4c9de39ff019` (pushed FIRST with the explicit refspec `git push origin integration/board-quick-ref-ids:latest`; this HANDOFF commit is pushed AFTER the tag and therefore advances the trunk one docs commit past the tag — the house pattern).
- **Tag:** `v0.33.19` — annotated object `07662ae84114fa7bbac9178759ac8a77d766fb88`, peel `4a85305dfc5591cd417aa8cf934d4c9de39ff019`. Both refs verified on origin.
- **VERSION SLOT ACTUALLY USED: `v0.33.19`.**
- **Field names chosen:** `quick_ref_job_id` / `quick_ref_instance_id`.
- **Guideline text:** `agents/ari/tools_note.md`, section `## Board — Durable Cross-Instance Work Items` (**lines 262-315**); the four new clauses are **lines 281-296**.

## The slot — two collisions, resolved by yielding twice

The commission said "next free version slot is v0.33.17". That was already wrong when the lane opened, and it went wrong twice more while the lane ran:

1. **v0.33.17** was HELD by the disk-watchdog settle-fix lane (its `sonic/vehicle-v03317` already carried the four version sites at 0.33.17). This lane re-derived to **v0.33.18** and cut a full vehicle for it at **10:15:28Z**.
2. **v0.33.18** was then TAKEN MID-FLIGHT by the disk-watchdog census-liveness lane at **10:17:31Z** — 2m03s after this lane's cut. It pushed (`a61a4e3f5`) and tagged (object `c0d8a1401`, peel `a61a4e3f5`) while this lane was verifying. That tag is SPENT and was never re-cut; this lane's `v0.33.18` vehicle commit (`76fa81151`) was DISCARDED, not re-cut.
3. This lane therefore took **v0.33.19**, measured free on all three surfaces immediately before the tag was cut.

House rule applied verbatim: **"A slot another lane holds is not free, and a gap in the line is cheaper than a collision."** Nest anomaly `7a3cb5f8` records the race (root cause: slot derivation is a non-atomic advisory read across tag/branch/worktree — two lanes checking within a two-minute window both legitimately see the slot free).

**THE HONEST POSITION ON THE CONTENT.** This lane's content tip `d8d5217e0` is an ANCESTOR of the `v0.33.18` tag — the census-liveness cut was branched from it, so **the board quick-ref code shipped inside the released v0.33.18 tree**, and the v0.33.18 CHANGELOG entry already names our ALTER migration as its migration delta. **The v0.33.18 -> v0.33.19 delta is therefore 6 files: a HANDOFF doc, the CHANGELOG entry, and the four version lines. This cut adds NO new product content and re-introduces none — it supplies the board quick-ref change with its OWN release record and tag.**

## Files touched across modules

**M1 — board-quick-ref-schema** (branch `feature/board-quick-ref-schema`, tip `ed659eede`, merge commit `7349e0e10`):
- `daemon/models/board.py` — `BoardItem` gains two nullable TEXT columns `quick_ref_job_id` / `quick_ref_instance_id` (OPAQUE quick-reference pointers, NOT a second linked-job list).
- `daemon/migrations/versions/20270102_120000_add_board_quick_ref_columns.sql` (NEW) — UP: two `ALTER TABLE board_items ADD COLUMN ... TEXT`; DOWN: the matching `DROP COLUMN` pair; PRECONDITION sqlite>=3.35.0.
- `daemon/manager.py` — two `_ensure_postgres_columns` entries (`ADD COLUMN IF NOT EXISTS`) with a house-style comment block.

**M2 — board-quick-ref-service** (branch `feature/board-quick-ref-service`, tip `a3d19e003`, merge commit `e5b3da7fc`):
- `daemon/services/board_service.py` — `create_item` / `update_item` gain the two keyword-only params; `MAX_QUICK_REF_LENGTH = 128`; `_validate_quick_ref` / `_normalize_quick_ref`; the three-way update; `_row_to_item` emits BOTH keys on every item.
- `daemon/tools/board_tools.py` — `BoardCreateInput` / `BoardUpdateInput` gain the two fields; `board_create` / `board_update` forward them; the four `_full_doc_` strings document them.
- `tests/unit/tools/fixtures/module_level_inputs_a_base.json` — RE-BLESSED from the real factory (only the four new property leaves moved; `meta.base_commit` stays the literal `670b4e6ba`; `meta.rebaseline` rewritten as a new block, the superseded 2026-11-26 block preserved as `meta.rebaseline_2026_11_26`).

**M3 — board-quick-ref-guideline** (branch `feature/board-quick-ref-guideline`, tip `098042b61`, merge commit `bc342051f`):
- `agents/ari/tools_note.md` — the Board section gains the REQUIREMENT, the empty-is-legal clause, the not-a-second-linked-job-list clause and THE RECOVERY MOVE, plus the tool-reference updates.
- `agents/.prompt-artifacts.sha256` — re-stamped in the SAME commit (253 artifacts).

**M4 — board-quick-ref-tests** (branch `feature/board-quick-ref-tests`, tip `7ab135c8d`, merge commit `d8d5217e0`):
- `tests/unit/test_board_service.py` — `ITEM_FIELDS` + `TestQuickRefFields` (22 tests).
- `tests/unit/tools/test_board_tools.py` — `ITEM_FIELDS`, the `_item()` fixture, the exact-set tool-schema pins (the two new names spelled out), `TestQuickRefFields` (4 tests).
- `tests/migration/test_board_index_parity.py` — `EXPECTED_COLUMNS["board_items"]` + the column check restructured to the create-UNION-ALTER union (+ ALTER-declares-exactly-two + model==union + "the CREATE .sql was not edited").
- `tests/migration/test_board_runner_apply_rollback.py` — the two-migration lifecycle (scoped dir carries both files; rollbacks NEWEST-FIRST) + `TestQuickRefAlterMigration` (6 tests).
- `tests/unit/tools/test_module_level_inputs_a.py` — docstring-only fix (the `meta.rebaseline` prose).

**M5 — board-quick-ref-release-vehicle-v03319** (branch `feature/board-quick-ref-vehicle-v03319`, tip `1577d2894`, merge commit `ff6875007`):
- `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py` — the four version sites `0.33.18 -> 0.33.19`.
- `CHANGELOG.md` — the `## [v0.33.19]` entry.
- The floor pair files were deliberately NOT touched (see Known risks).

A further merge commit `4a85305df` brings `origin/latest` (`cc737282e`, the v0.33.18 census-liveness cut handoff doc) IN — never rebased.

## What changed

Board items now carry two OPAQUE quick-reference pointers — `quick_ref_job_id` and `quick_ref_instance_id` — naming the RUNNING job and instance the item describes, so a successor Ari can `instance_get` / `job_messages` / `job_continue` a dead seat instead of doing archaeology.

- **Settable at `board_create`; updatable at `board_update` with THREE-WAY semantics:** `None` (omitted OR an explicit null) = UNCHANGED; an explicit empty string `""` = CLEARED (stored NULL); a non-empty string = SET (stored stripped). A whitespace-only value is treated as EMPTY.
- **Empty is ALWAYS legal** — an empty or omitted field never blocks a create or an update; it means "no running item is attached".
- **Both keys ride on every projection** (`_row_to_item` is the single projection) — so `board_list` and `board_get` return them for free.
- **Bounded to 128 chars** on the stripped value; a non-string or over-long value is a `BoardValidationError` through the house `ERROR: ...` envelope (tools never raise). No FK, no existence check — they are OPAQUE.
- **`linked_job_ids` / `add_job_id` semantics are UNCHANGED** (grow-only, append-only); the new fields never touch that list.
- **`updated_at`** is bumped only on a real value change (no-op / same-value / clear-of-NULL do not bump).
- **Guideline** (`agents/ari/tools_note.md:262-315`): the obligation to set both pointers on a running item, the plain empty-is-legal clause, the not-a-linked-list clause, and the recovery move (`instance_get` -> if TERMINATED read state + `job_messages` -> continue via `job_continue`, re-dispatch, or clean its worktree).
- **Schema**: SQLite gets the two columns from the new ALTER migration (runner tolerates "duplicate column name"); PG gets them from `create_all` on fresh DBs and from the two `_ensure_postgres_columns` entries on existing ones. The CREATE migration `20261020_060000_create_board_tables.sql` was NOT edited.

## What is UNTESTED

- **No PostgreSQL leg was run.** The `.sql` runner is a SQLite no-op on PG; the PG path (`create_at` + `_ensure_postgres_columns`) is unexercised by this lane. The `_ensure_postgres_columns` entries were verified by inspection only.
- **No daemon was booted and nothing was promoted.** No `/healthz`, no live board write through a running daemon, no end-to-end tool invocation against a live Ari.
- **The staged binary was built and provenance-verified but NEVER STARTED.**
- **The FE artifact was built and staged but never served** (no browser rendered the bundle).
- **The 11 pre-existing `tests/test_api.py` failures were NOT diagnosed** (see Known risks).
- **The `agents/ari/tools_note.md` prompt-budget breach was NOT closed** (see Known risks).
- **The full repository suite was NOT run.** Only the pinned and related files listed under "How to verify".
- **The integration seams are not covered by any automated check:** the five `--no-ff` merges were verified by inspection (disjoint file sets, no conflict) and by re-running the pinned tests on the merged tree. No test asserts the merged tree equals the module union.
- **`uv lock` / `uv sync` were never run** — the `uv.lock` change is the one version line (the house precedent), so the lock's consistency with a fresh resolve is unverified by tooling.
- **The tool->service forwarding is pinned conditionally** in one test (it asserts the ids reach the service when the input schema exposes them).
- **The whitespace-only pointer decision** is M2's extension of the brief (the brief named only `""`); it is tested but was specified by this lane, not by the commission.

## Known risks

- **SLOT CONTENTION — the dominant risk of this release (nest anomaly `7a3cb5f8`).** Three slots were in play in one afternoon. v0.33.17 was held by the settle-fix lane; v0.33.18 was taken mid-flight by the census-liveness lane 2m03s after this lane cut it; this lane's `v0.33.18` vehicle (`76fa81151`) was discarded and re-cut as v0.33.19. **If another lane takes v0.33.19 before the tag push, the tag push is REFUSED (a pushed tag is never re-cut) and the slot must be re-derived again.** The three-surface check is advisory, not atomic.
- **The content already shipped in v0.33.18.** A reviewer reading the v0.33.18 tree will find the board quick-ref code there. That is expected and correct (content tip `d8d5217e0` is an ancestor of the v0.33.18 tag). **This release adds no product content.**
- **The floor pair was DELIBERATELY NOT re-pinned** — it stays `fd26b10328fc3f8319274c1eab032de01f885ee2` (`PIPELINE_SCRIPTS_FLOOR_COMMIT` in `daemon/tools/upgrade_tools.py` and `PIPELINE_SCRIPTS_REV` in `scripts/upgrade/lib.sh`), which is the merge that introduced the current ceremony-relevant `scripts/upgrade` semantics (v0.33.18's content merge). This cut touches none of them, so re-pinning backwards to this lane's older content merge would REGRESS the floor. Both stage gates PASSED on it (`stamp validated: ... is a resolvable commit sha == the floor (W-2/T6.4/D6-8)` and `stamp coverage validated`). **This differs from the v0.33.16/v0.33.17/v0.33.18 precedent, which re-pinned to their own content merge** — the difference is deliberate and explained in the CHANGELOG entry.
- **`ENSEMBLE_ROLLBACK_SAFE=1` was set as an EXPLICIT adjudication at stage**, because the full-history grep matches the `DROP COLUMN` DOWN block of the board ALTER migration (`contains_contract_phase=true`). Basis — the gate's own stated condition verbatim: the migration delta between the previous release tag `v0.33.18` (`a61a4e3f5`) and `v0.33.19` is **EMPTY** (measured: 0 files under `daemon/migrations/versions/`). The destructive DDL shipped in v0.33.18, before this cut. This is the v0.33.17 precedent (empty delta -> sanctioned explicit adjudication).
- **`ENSEMBLE_UPGRADE_LIVE=1` was set** — `stage.sh live` refuses without it (documented env gate).
- **PRE-EXISTING REDS, measured first-hand and NOT introduced by this cut:**
  - `tests/test_api.py` — **11 failures / 36 passed**, identical on a pristine base tree (`git archive 1e24a5f87`, zero changes of this lane): an asyncio event-loop isolation issue inside that file. Single-test runs pass; the file-level run fails. Not diagnosed.
  - `tests/unit/test_ari_tools_note_budget.py` — **2 failures**, red AT BASE: `agents/ari/tools_note.md` was **33,380 chars / 8,464 cl100k tokens** against caps 33,000 / 8,300 on the pristine lane base. The mandated guideline content deepens it to **34,684 / 8,787**. Closing it requires DELETING pre-existing always-injected prompt doctrine — out of this commission's fence. **Named standing debt** (see `.agents/shared/planning/token-cost-optimization/`).
- **The 4 commit-graph merges were made with `--no-ff`**; the merge commit `4a85305df` has `origin/latest` as its second parent.
- **The stage advanced the scripts-pin worktree** (`/home/nea/ensemble-src-wt-scripts-pin`) from `a61a4e3f5` to `4a85305df` — a `stage.sh` side effect, not a hand edit.
- **The stage tree is left in place for the ceremony** (`/home/nea/ensemble-src-wt-stage-v0.33.19`, detached at the tag, carrying both provenance sidecars) — it is G3-protected and closed by the ceremony lane after the promote.
- **`releases/state.json` `current` is STILL `v0.33.16`** — no flip was performed; `promote.sh` owns `current` and the promote nonce is the FRONT DOOR's.
- **The FE `artifact_sha256` is IDENTICAL to the v0.33.17/v0.33.18 stages** (`3b56cfba...c6a071`) — expected and correct: `git diff a61a4e3f5..4a85305df -- frontend/` is empty, so the UI did not change. Read it as confirmation, not as a stale artifact.
- **The shared venv's editable install** — this lane verified that every test run imported from the tree under test (`daemon.__file__` = `/home/nea/wt-board-quickref/daemon/__init__.py`, `sys.path[0]` = cwd). A verifier must keep pinning to the tree under test.

## How to verify

```bash
cd /home/nea/wt-board-quickref            # or any clean checkout of v0.33.19
export PY=/home/nea/ensemble-src/.venv/bin/python   # pin the tree via cwd; check `import daemon`

# 1. the commission's pinned test command — 155 passed
$PY -m pytest tests/unit/test_board_service.py tests/unit/tools/test_board_tools.py \
    tests/migration/test_board_index_parity.py tests/migration/test_board_runner_apply_rollback.py -q

# 2. the wider pins (byte-identity fixture, board gap/registration, prompt baseline, migration guards) — 108 passed
$PY -m pytest tests/test_api.py::test_health_check tests/unit/tools/test_module_level_inputs_a.py \
    tests/unit/test_board_gap_pins.py tests/unit/test_board_registration.py \
    tests/test_prompt_artifact_baseline.py tests/migration/test_migration_dup_prefix_guard.py -q

# 3. the migration system (ledger/checksums) — 22 passed
$PY -m pytest tests/test_migration_system_comprehensive.py -q

# 4. the prompt-artifact baseline at the release tip
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree <tree>

# 5. the release shas (by recipe, never a spelled-out sha inside prose)
git rev-parse v0.33.19^{commit}          # 4a85305dfc5591cd417aa8cf934d4c9de39ff019
git rev-parse v0.33.19                   # annotated object 07662ae84114fa7bbac9178759ac8a77d766fb88
git ls-remote --tags origin refs/tags/v0.33.19 refs/tags/v0.33.19^{}

# 6. the honest reds (both pre-existing, verified on a pristine base tree)
$PY -m pytest tests/unit/test_ari_tools_note_budget.py -q   # 2 failed, 44 passed (base: same 2)
$PY -m pytest tests/test_api.py -q                            # 11 failed, 36 passed (base: same 11)

# 7. what the v0.33.19 cut actually is (6 files, no migration)
git diff --stat v0.33.18^{commit}..v0.33.19^{commit}
git diff --name-only v0.33.18^{commit}..v0.33.19^{commit} -- daemon/migrations/versions/   # empty
```

## Bash-raises used

none — every command ran inside the default 600 s budget (the two long stage builds ran through `proc`, not a blocking bash call).

## Complexity self-assessment

**MEDIUM** — as assessed at plan-open and unchanged. Two surfaces (the board tool schema and the Ari prompt guideline), a schema change with 3-site parity (model / `.sql` / PostgreSQL mirror), three canonical shape pins plus a re-blessed byte-identity fixture, a prompt-baseline re-stamp, and a release cut. No module exceeded a single sonic-coder turn, and the file partition was disjoint across all five modules. No handover was raised.

**The stage (measured).** Stage receipt, verbatim from `stage.sh live`:

    upgrade-stage[live]: staged release v0.33.19 at /home/nea/agents-ensemble/releases/v0.33.19 (rollback_safe=true source=explicit=true known_schema_gen=20270102_120000_add_board_quick_ref_columns.sql contains_contract_phase=true) — NO flip performed (promote.sh owns current)

- Gate `ENSEMBLE_UPGRADE_LIVE=1`: required (documented env gate).
- Gate `ENSEMBLE_ROLLBACK_SAFE=1`: explicit; basis = the **EMPTY** migration delta between `v0.33.18` and `v0.33.19` (measured 0 files).
- `manifest.json`: version `v0.33.19`, binary_version `0.33.19`, source_commit `4a85305dfc5591cd417aa8cf934d4c9de39ff019`, scripts_pin_commit `4a85305dfc5591cd417aa8cf934d4c9de39ff019`, pipeline_scripts_floor_commit = pipeline_scripts_rev = `fd26b10328fc3f8319274c1eab032de01f885ee2`, rollback_safe `true`, known_schema_gen `20270102_120000_add_board_quick_ref_columns.sql`, contains_contract_phase `true`, binary_sha256 `9b710fa3645f84eaa473c4aae4bed90f347c8e4a1d4aba6adbd6f63f61c04fa2`, frontend_tree_sha256 `173135f5c2513dcafdafcbbba9d3acea2067b0ba50eeffbfa3ae936369208c6d`, staged_at `2027-01-02T10:47:07Z`.
- Backend provenance sidecar `dist/ensemble-prod.build-provenance.json`: git_head `4a85305dfc5591cd417aa8cf934d4c9de39ff019`, git_dirty `false`, artifact_sha256 `9b710fa3645f84eaa473c4aae4bed90f347c8e4a1d4aba6adbd6f63f61c04fa2`, build_at `2027-01-02T10:38:11Z`, build_tool `pyinstaller:ensemble.spec`.
- Frontend provenance sidecar `frontend/dist/frontend/browser/index.html.build-provenance.json`: git_head `4a85305dfc5591cd417aa8cf934d4c9de39ff019`, git_dirty `false`, artifact_sha256 `3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071`, build_at `2027-01-02T10:41:57Z`, build_tool `npm run build:frontend`.
- `releases/state.json` `current` = `v0.33.16`, `in_flight` = null — **no flip**.
- Stage gates that PASSED: L1 tip-identity (`HEAD == origin/latest == tag`), the stage disk headroom gate (avail 21,733,269,504 B >= 12 GiB floor), the stamp gates (`W-2/T6.4/D6-8` resolvable + equal + floor-is-ancestor), the executor-family stamp coverage, the prompt-artifact baseline (253 artifacts), and the staleness-predicate entry check.

**Worktree close-gate receipts (in the order closed).**

- `wt-close: path=/home/nea/wt-board-m3 branch=feature/board-quick-ref-guideline tip=098042b6 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.board-quick-ref-m3,wt.active.feature/board-quick-ref-guideline.board-quick-ref-ids registry: before=75 after=73`
- `wt-close: path=/home/nea/wt-board-m1 branch=feature/board-quick-ref-schema tip=ed659eed guards=G2,G1,G3,G4 rc=0 kv=wt.claim.board-quick-ref-m1,wt.active.feature/board-quick-ref-schema.board-quick-ref-ids registry: before=71 after=70`
- `wt-close: path=/home/nea/wt-board-m2 branch=feature/board-quick-ref-service tip=a3d19e00 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.board-quick-ref-m2,wt.active.feature/board-quick-ref-service.board-quick-ref-ids registry: before=70 after=68`
- `wt-close: path=/home/nea/wt-board-m4 branch=feature/board-quick-ref-tests tip=7ab135c8 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.board-quick-ref-m4,wt.active.feature/board-quick-ref-tests.board-quick-ref-ids registry: before=65 after=64`
- `wt-close: path=/home/nea/wt-board-quickref branch=integration/board-quick-ref-ids tip=4a85305d guards=G2,G1,G3,G4 rc=0 kv=wt.claim.board-quick-ref-integration` — recorded separately in the final report (this tree is closed last, after this HANDOFF is committed and pushed).
- `wt-refuse: path=/home/nea/ensemble-src-wt-stage-v0.33.19 guard=G3` — release-stage tree, detached at the tag, carrying both provenance sidecars; G3 PROTECTED, closed by the ceremony lane after the promote.
- The three `ensemble-src-wt-*-v03317` trees belong to the settle-fix lane and are NOT this lane's to close or count.
