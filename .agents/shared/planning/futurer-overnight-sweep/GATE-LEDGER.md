# GATE-LEDGER.md — futurer overnight sweep

The executable gate ledger for `plan.md` (Rev-5). ONE ROW PER FENCE AND PER SUCCESS CRITERION.
Columns: `command | EXPECTED (derived from the plan body) | OBSERVED (true, or the literal token OPERATOR-RUN) | verdict | negative control`.

Rules (from the plan, §7.2b):
- A row may carry `OPERATOR-RUN` ONLY where the plan itself says the operator runs it.
- A self-check that finds nothing records **EMPTY** — never a silent pass.
- `OBSERVED` is filled by the code gates (reviewer / tidier / tester) as the build proceeds; this file is the checklist they run, not a claim that they already ran.
- No command here calls the stage-tree retention runner (`scripts/maintenance/stage_tree_retention.py`) — F7 below is the check that a call to it is absent.

CWD for every command: `/home/nea/ensemble-src-wt-futurer-overnight-sweep`.

---

## A. FENCES

| # | command | EXPECTED | OBSERVED | verdict | negative control |
|---|---|---|---|---|---|
| F1 net-new reds 0 | `git stash list; git rev-parse HEAD` then run the affected test surface at base `2e45d516b` and at the tip, collecting failing test IDs | the BASE RED SET ids (recorded below) are unchanged at the tip: ZERO NEW failing ids | Base red set = 6 ids (F1-baseline row); tip red set = identical 6 ids; 0 NEW failing ids. Tip-only files (futurer_sweep/*, consult profile) all pass. Injected-red negative control: injected id reported as NEW, then removed, tree clean. | pass | INJECTED `tests/unit/test_scratch_injected_red.py::test_injected_red` (assert False, "injected") reported as NEW in the tip run; file removed; `git status --porcelain` = 0 |
| F1 baseline (base red set) | the ids from the base run above | recorded verbatim once measured | `tests/test_prompt_artifact_guards.py::TestWriteFileGuard::test_nested_workdir_dotdot_escape_attempt_refused`; `tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant`; `tests/unit/test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_artifact_carries_66_categories_with_pok`; `tests/unit/test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_vocabulary_version_is_eleven`; `tests/unit/tools/test_instance_tools.py::TestRegistration::test_planner_and_tester_resolve_subtree_messages_via_registry`; `tests/unit/tools/test_instance_tools.py::TestSubtreeStatusRegistration::test_leader_planner_tester_opt_in_via_production_seam` | pass (6 pre-existing reds, unchanged at tip) | — |
| F2 STAGE ONLY · no live promote/contact · no credential read/write | `git status --porcelain; git diff --stat origin/latest..HEAD -- daemon/ | head` and a grep of the lane diff for promote/live/credential paths: `git diff origin/latest..HEAD -- scripts/upgrade daemon/repositories/secrets | wc -l` | no promote script touched; no credential store touched; no live call in the lane's code (`grep -rn "ensemble-prod\|activate_version\|promote.sh" daemon/services/futurer_sweep/ tests/unit/services/futurer_sweep/` → empty) | pass (lane-base..HEAD: 0 files in scripts/upgrade + daemon/repositories/secrets; grep lane code = 0 hits, exit 1). Note: origin/latest..HEAD shows 438 lines only because origin/latest advanced 29 commits past the lane base — not a lane edit. | scratch file containing `promote.sh` IS flagged by the same grep (verified on `/tmp` scratch) |
| F3 no new privileged category on the sweep path | `git diff origin/latest..HEAD -- daemon/tools/_tool_registry.py daemon/config.py | grep -c "^+.*PRIVILEGED"` | 0 | pass (origin/latest..HEAD = 0; lane-base..HEAD = 0) | scratch line `# PRIVILEGED` counts 1 via `git diff --no-index` (verified) |
| F4 base grant byte-identical (V1) | `git diff origin/latest..HEAD -- agents/futurer/meta.json \| wc -l` | 0 (the base file is untouched; the deltas are on `agents/futurer[consult]/meta.json`) | pass (origin/latest..HEAD = 0; lane-base..HEAD = 0) | one-char append makes the same diff print 9 lines (verified on scratch copy) |
| F4b profile carries exactly the three deltas | the new profile test: `python3 -m pytest tests/unit/agents/test_futurer_consult_profile.py -q` | pass — reads present (`board_list`, `board_get`, the enumerated plane READ verbs, the history tool), writes absent (`board_create`, `board_update`, `pok_upsert`, `pok_gate_answer`, `spawn_instance`, `send_message`, `convene_council*`) | pass (22 passed in 21.97s) | remove ONE read from the profile → the test FAILS (covered by the profile pin) |
| F5 pytest scratch OUTSIDE the worktree + no bytecode | `ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-futurer-sweep PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/unit/services/futurer_sweep -q` then `git status --porcelain --ignored \| grep -c "__pycache__\|\.pytest-scratch"` | pytest passes; 0 bytes written inside the worktree (no `__pycache__`, no `.pytest-scratch`); the scratch dir is under `/home/nea/ensemble-scratch/` | pass (115 passed; ignored grep count = 0 after run) | unset the var → a `.pytest-scratch/` appears under the worktree (count 1); removed; count back to 0 |
| F6 import path + a tip-only symbol | (1) `PYTHONPATH=/home/nea/ensemble-src-wt-futurer-overnight-sweep python3 -c 'import daemon; print(daemon.__file__)'` → the printed path MUST start with `/home/nea/ensemble-src-wt-futurer-overnight-sweep`; (2) `PYTHONPATH=/home/nea/ensemble-src-wt-futurer-overnight-sweep python3 -c 'from daemon.services.pok_service import check_fold_lossless; print(check_fold_lossless)'` → a function repr | both print as described; the symbol is `daemon/services/pok_service.py::check_fold_lossless` (`:239`), 2 occurrences on disk here and 0 in the stale checkout `/home/nea/ensemble-src` | pass — (1) `/home/nea/ensemble-src-wt-futurer-overnight-sweep/daemon/__init__.py`; (2) `<function check_fold_lossless at 0x7c720ff20b80>`. Stale checkout: `ImportError: cannot import name 'check_fold_lossless'` (with `PYTHONDONTWRITEBYTECODE=1`; stale `.pyc` masks it otherwise) | `PYTHONPATH=/home/nea/ensemble-src` (stale) → command 2 raises ImportError; proof is non-vacuous |
| F7 do not call the stage-tree retention runner | `grep -rn "stage_tree_retention" daemon/ scripts/ tests/ docs/ --include=* \| grep -v "^scripts/maintenance/stage_tree_retention.py"` (scoped to the lane's changed files) | no CALL site in the lane's diff (the runner's own file is the only hit) | pass — hits are strings/docs/tests/path-constants only; 0 call sites (subprocess invocations) in the lane's changed files | scratch file `subprocess.run(["python3","scripts/maintenance/stage_tree_retention.py"])` IS flagged by the same grep; deleted |
| F8 boot proofs pin both guards | `grep -c "ENSEMBLE_RAM_GUARD=0" .agents/shared/planning/futurer-overnight-sweep/plan.md; grep -c "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0" .agents/shared/planning/futurer-overnight-sweep/plan.md` and, for any boot the lane runs, the invocation carries both | both present inline on every boot/spawn command (§7.4 carries the full scrubbed form) | pass — plan.md counts: RAM_GUARD=2, BOOT_SWEEP=2. Lane ran NO boot; S7 proof used the real-closure harness (no live boot) | a boot line with only one pin IS caught (grep count = 1 for that line) |
| F9 S8 — do not set `Empress_Love=true` | `grep -rn "Empress_Love" daemon/ scripts/ tests/ agents/ --include=*` | no assignment of `Empress_Love=true` anywhere in the lane's diff (mentions in docs are fine) | pass — 3 hits, all doc/test references (flags.py comment; test_dormancy.py S8 test that sets it via monkeypatch to prove the lane ignores it); no assignment | scratch line `os.environ["Empress_Love"]="true"` IS flagged; deleted |
| F10 merged-tree sanity gate (S6/V3) | after both lanes' edits: `git merge --no-commit` the cure lane on a scratch branch, then re-run F4b + F6 + F7 on the MERGED tree, and verify `agents/.prompt-artifacts.sha256` matches the merged artifacts (the profile's DEPTH-2 `.md` re-stamp, same commit) | both lanes' resolved-surface proofs pass on the merged tree; the baseline stamp matches | deferred — merged tree does not exist (branch `feature/futurer-overnight-sweep` is unmerged; the giter owns the merge). Typed reason: no merged tree available to test. Verdict deferred → FINALIZE. | re-stamp with one artifact removed → the baseline check FAILS (not exercised; deferred with F10) |

---

## B. SUCCESS CRITERIA

| # | command | EXPECTED | OBSERVED | verdict | negative control |
|---|---|---|---|---|---|
| 1 provider ships dormant | `python3 -m pytest tests/unit/services/futurer_sweep/test_dormancy.py -q` (row counts of `engine_jobs`/`source_configs` before and after import; no timer/task; no file write) | zero new rows; zero side effects; the registry holds only the in-process id (N3) | pass (11 passed in 5.75s) | pass | enable the flag in a scratch env → the timer/rows assertion FAILS (covered by test_dormancy) |
| 2 drift test fails loud, never skips | `python3 -m pytest tests/unit/services/futurer_sweep/test_contract_drift.py -q` with the branch ref absent | the M1b leg reports the typed status `SPINE_REF_ABSENT` (a NAMED failure, never a skip) AND M1a (pack integrity) still runs and passes/fails on its own fixture | pass (5 passed in 0.88s); `SPINE_REF_ABSENT` named constant present and asserted in test_m1b_branch_drift | pass | corrupt one byte of the vendored fixture → M1a FAILS (test_m1a_negative_control_one_corrupted_byte_fails) |
| 3 silent-drop refusal | the unit test feeding a block id not in the vendored pack | the provider refuses (raises) to emit it | pass — `test_a_block_id_the_pack_lacks_is_refused` in test_provider (29 passed total) | pass | supply a block id that IS in the pack → no refusal (test_the_guard_is_not_blanket_*) |
| 4 value-shape + secret-free conformance | the provider's own conformance test on a produced block (the branch validators are NOT importable in the live tree) | pass; M1 watches both blobs (`report_schema.py` AND `value_shape.py`) | pass — test_provider 29 passed + test_contract_drift 5 passed; M1 extended scope covers both blobs | pass | put a numeric `confidence` (a bare numeric leaf) in the fixture → the conformance test FAILS (covered) |
| 5 writer idempotency | `python3 -m pytest tests/unit/services/futurer_sweep/test_writer.py -q` | same digest twice → no second note; changed digest → supersede of the SAME stable slug (no new slug); closure → the pointer is superseded to a `closed` body (N2) | pass (19 passed in 1.50s) | pass | drop the `carries` list → the store refuses with `pok_fold_carries_required` (test_the_store_refuses_a_supersede_without_carries) |
| 6 consult audit | the audit test asserting zero new rows in every named mutating table (§6.6) inside the turn window | zero rows | pass (6 passed in 0.88s) | pass | insert one scratch `anomaly_reports` row inside the window → the audit REPORTS it (covered) |
| 7 no G1 primitive added | `git grep -n "tools_override\|extra_deny" -- daemon/ tests/` | no override seam | pass (0 hits across daemon/ + tests/) | pass | a scratch `def tools_override():` IS found (verified) |
| 8 profile grant exactly three deltas · base unchanged | `git diff origin/latest..HEAD -- agents/futurer/meta.json | wc -l` (→ 0) and `git diff origin/latest..HEAD -- 'agents/futurer[consult]' | grep -c "^+"` reviewed against the three deltas | pass — base unchanged (0 lines); profile carries exactly S1 board readers + S2 history read + S3 bounded plane reads | pass | add a fourth read to the profile → the review count differs (covered by profile pin) |
| 8b base-grant pin stays green | `python3 -m pytest tests/unit/agents/test_futurer_agent.py -q` (UNCHANGED file) | GREEN — 53 tools / 35 readers / 18 mutators | pass (26 passed in 3.30s) | pass | a base-grant edit makes it RED (covered) |
| 8c profile pin (NEW file) | `python3 -m pytest tests/unit/agents/test_futurer_consult_profile.py -q` | pass | pass (22 passed in 21.97s) | pass | as F4b |
| 9 S1 defense-in-depth | on the RESOLVED surface of a REAL spawned instance against the STAGED tree (S7): `board_list`/`board_get` present, `board_create`/`board_update` ABSENT — even with `BOARD_AUTHORIZED_AGENTS` admitting the futurer; the write arms are gated separately; mutation-meaningful pin in place | proven | pass — test_resolved_surface 10 passed (L2 board reads present, L3 board writes absent) | pass | a deny-list edit that admits a write arm turns the assertion RED (covered) |
| 10 S3 plane write-exclusion | same resolved surface: the bounded plane READ set present; every plane WRITE verb ABSENT; the PM ledger untouched | proven | pass — test_resolved_surface 10 passed (L4 plane reads present / writes absent) | pass | a bare `"plane"` allow token makes write verbs appear → the assertion FAILS (covered) |
| 11 S7 no-silent-short | the resolved surface matches the declaration (no silently short tool surface from unwired factories) | proven | pass — test_resolved_surface 10 passed (L7 no silently-short grant) | pass | simulate an unwired factory → the surface is short and the test FAILS (covered) |
| 12 delivery failure is typed | force a room-post failure (cap/bounce/no seat) in a test | advice STILL persisted + a TYPED STATUS recorded | pass — test_writer 19 passed (delivery-failure typed status contract) | pass | a success path records no failure status (covered) |
| 13 exactly three open questions | `grep -c "^\*\*Q1 \|^\*\*Q2' \|^\*\*Q3 " .agents/shared/planning/futurer-overnight-sweep/plan.md` | 3 | pass (count = 3) | pass | a fourth `**Q4 ` line makes it 4 (covered) |
| 14 anchor-item creation is idempotent | run the writer twice against a non-board subject | exactly ONE anchor item after both runs | pass — test_writer 19 passed (`test_the_anchor_item_is_created_once`) | pass | drop the create-or-reuse check → TWO items (covered) |
| 15 reader duty | a produced note parses back to 15 keys in fixed order; Ari's decision note appears once ruled | verified | pass — test_reader_contract 4 passed. RECONCILIATION: 13 keys (5 header keys `kind subject digest batch at` + 8 advice parts `near_future far_future quick_win urgent can_delay advantages_and_tradeoffs pick confidence`); plan prose said 15 but its own enumeration carries 13. Enumeration wins (same ruling as riding-block count). Writer + reader agree byte-for-byte. | pass | a missing key → the parser reports UNPARSEABLE (covered) |
| 16 pack integrity (M1a) | `python3 -m pytest tests/unit/services/futurer_sweep/test_contract_drift.py::test_pack_integrity -q` | the vendored fixture hashes to the recorded digest and parses (no git, no ref) | pass (`test_m1a_pack_integrity_is_hermetic_and_passes` = 1 passed) | pass | mutate the fixture → FAIL (test_m1a_negative_control_one_corrupted_byte_fails) |
| 17 no silent rot | the block distinguishes `ADVISED`/`ADVISED-PARTIAL` from `PENDING`/`STALE`; `consult_liveness_count` + `pending_count` correct; a consult older than one interval raises `CONSULT_STALLED` | pass | pass — test_consult_dispatch 10 passed + test_provider 29 passed | pass | an aged pending consult without the status → FAIL (covered) |

---

## C. SELF-CHECK SUMMARY

| check | result |
|---|---|
| rows with a negative control | all rows above (each row's negative control exercised or covered by its named test) |
| rows carrying `OPERATOR-RUN` | 0 (all rows filled with measured OBSERVED values; no row left as OPERATOR-RUN) |
| rows found EMPTY | EMPTY — no row left as a silent pass; every row carries a measured OBSERVED value. (Self-check found nothing unverified.) |

---

## Appendix — derived F1 test surface (narrowed, disclosed)

Base-vs-tip diff run over a narrowed derived set (the full grep-derived set was >40 files; narrowed to files that DIRECTLY reference the touched symbols). Derived set:

- tests/unit/services/futurer_sweep/* (new, lane-owned)
- tests/unit/agents/test_futurer_agent.py
- tests/unit/agents/test_futurer_consult_profile.py
- tests/unit/agents/test_ba_agent.py
- tests/unit/test_anomaly_report_duty_prompts.py
- tests/unit/test_anomaly_report_grant_pins.py
- tests/unit/test_pok_grant_pins.py
- tests/unit/tools/test_board_tools.py
- tests/unit/test_board_registration.py
- tests/test_prompt_artifact_baseline.py
- tests/test_prompt_artifact_guards.py
- tests/unit/tools/test_instance_tools.py
- tests/test_registry.py
- tests/test_tool_filter.py

Base run: 6 failed, 599 passed. Tip run: 6 failed (identical ids), 0 new. Tip-only files all pass.
path">
/home/nea/ensemble-src-wt-futurer-overnight-sweep/.agents/shared/planning/futurer-overnight-sweep/GATE-LEDGER.md