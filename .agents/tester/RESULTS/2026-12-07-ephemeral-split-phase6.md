# ephemeral-split — Phase 6 receipt report (packs + mutation proofs + the receipt set)

Lane `feature/ephemeral-split` · base `ff412017d` → tip `b67186ca2` (T6.1) + this receipt commit · 2026-12-07.
**Bulk evidence (EPHEMERAL — the split, demonstrated live):** `.ephemeral/tester/RESULTS/20261207T164352Z-phase6/`
(`r1-canary-ephemeral-shape.txt`, `r1-r5-seams-router.txt`, `r6-r10-receipts.txt`). The bulk dir is
git-ignored by the anchored `/.ephemeral/` rule and never commits; THIS file is the durable direct
`.md` and does commit — the shape-split itself is receipt (1).

## T6.1 — the eleven-pack family (REGISTERED in `.agents/tester/PACKS.md`, Phase 6 single ownership)

Ten new wrappers at `tests/packs/ephemeral_*_test.sh` + the credential pack EXTENDED
(`test/packs/credential_literal_scan_test.sh`, `timeout 900` override kept). Each ran GREEN once at
`ff412017d` (+ the uncommitted pack scripts — the only working-tree delta at run time; committed as
`b67186ca2`):

| Pack | Census (collected = passed, 0 deselected) | Wall |
|---|---|---|
| `ephemeral_router_unit_test` | 75/75 (router 35 + overlay 19 + doc-parity 8 + write-sites 13) | 4.7 s |
| `ephemeral_readthrough_unit_test` | 21/21 (11 + 10) | 0.9 s |
| `ephemeral_bash_write_side_test` | 22/22 (12 + 10) | 1.8 s |
| `ephemeral_commit_guard_test` | 81/81 (74 nodes; also carries the U-GATE policy legs) | 9.2 s |
| `ephemeral_kill_switch_test` | 27/27 | 2.5 s |
| `ephemeral_split_gate_test` | 8/8 (L1–L8; **L2 standing**) | 1.0 s |
| `ephemeral_allowlist_arms_test` | 11/11 | 0.7 s |
| `ephemeral_code_writers_test` | 6/6 | 0.6 s |
| `ephemeral_doc_deny_test` | 9/9 (5 + 4) | 0.5 s |
| `ephemeral_janitor_unit_test` | 44/44 | 2.2 s |
| `credential_literal_scan_test` (UPDATE) | 38/38 (23 + 15) | 47.0 s |

Mapping corrections vs the plan DRAFT (recorded in the PACKS.md block header): the DRAFT's
`tests/unit/services/test_ephemeral_leak_gate.py` does not exist — the L-legs landed as
`tests/unit/tools/test_ephemeral_gitignore_proof.py` (the split-gate pack) and the gate-policy legs
ride the commit-guard pack; `test_header_variants` and the §12 arms-leg names
(`test_walk_allowlist_arm_includes_ephemeral_and_prunes_near_misses`,
`test_both_agent_path_regexes_are_widened`) landed under different final names — the mutation table
below cites the ACTUAL nodes.

## T6.2 — the §4 mutation matrix, executed row by row (mutation → RED leg(s) → signature → restore → GREEN)

Every cycle: the mutation applied to the REAL bytes, the named leg(s) run alone, the original bytes
restored (sha256 verified), the primary leg re-run GREEN. Module/method ids are the ACTUAL nodes.

| Mutation | RED leg(s) | Signature (verbatim where required) | GREEN after |
|---|---|---|---|
| M-ROUTER-1 (redirect hook disabled) | `TestWriteSiteRedirect::test_write_file_redirects_ephemeral_class` + `::test_result_line_names_both_paths` | both FAILED (bytes land under `.agents/`; mirror absent; no `[ephemeral]` line) | YES |
| M-ROUTER-2 (precedence inverted, `max`→`min`) | `TestSpecificity::test_most_specific_wins_more_segments` + `::test_equal_segments_longer_literal_prefix_wins` | both FAILED (the wrong class id wins) | YES |
| M-ROUTER-3 (COW seed skipped) | `TestEditSiteCOW::test_committed_original_byte_identical_after_edit` + `::test_edit_of_committed_ephemeral_copies_on_write` | both FAILED | YES |
| M-MANIFEST-1 (self-matching pattern accepted) | `test_manifest_self_matching_pattern_fails_loud` | FAILED (`ManifestError` no longer raised by `_parse`) | YES |
| M-MANIFEST-2 (project override ignored) | `test_project_override_wins_over_default` + `test_override_adds_class` | both FAILED | YES |
| M-DEFAULT-1 (unmatched ⇒ ephemeral) | `TestFailSafe::test_unmatched_defaults_durable_across_both_layers` + `::test_unmatched_defaults_durable` | both FAILED (unknown path proposed for redirect — the fail-safe violation) | YES |
| M-RESULTS-1 (the dated `.md` receipt class routed ephemeral) | `TestResultsShapes::test_direct_dated_report_is_durable` + `TestCanonicalCoverage::test_canonical_class_list_is_fully_covered` | both FAILED (`.agents/tester/RESULTS/<YYYY-MM-DD>-*.md` proposed for redirect) | YES |
| M-RESULTS-2 (the served planning tree routed ephemeral) | `TestPlanningDurable::test_planning_subtree_is_durable` | FAILED (`.agents/shared/planning/**` named verbatim) | YES |
| M-OVERLAY-1 (omission disables) | `test_omission_never_disables_a_default_class` | FAILED | YES |
| M-OVERLAY-2 (loosening without `regenerability_test`) | `test_loosening_to_ephemeral_requires_regenerability_test` | FAILED (the asymmetry broken) | YES |
| M-PARITY-1 (a doc row the manifest lacks) | `test_seeded_doc_row_absent_from_the_manifest_reds` | SELF-MUTATION leg: the seed applied inside the leg; GREEN run = the tripwire's RED proof (`__seeded_extra__` named) | YES |
| M-SHADOW-1 (shadow by PRESENCE, the superseded D-6) | `TestReadThrough::test_both_present_committed_newer_wins` + `::test_both_present_tie_prefers_mirror_and_logs_shadow_tie` | FAILED: "M-SHADOW-1 RED signature: the stale mirror shadowed a newer committed copy" | YES |
| M-SUBBUDGET-1 (mirror sub-budget dropped) | `TestMirrorSubBudget::test_mirror_sub_budget_bounds_the_walk` | FAILED (`stopped_reason=ephemeral_budget` absent) | YES |
| M-WALK-1 / M-ALLOW-1 (the contextual `.ephemeral` walk arm dropped — M-ALLOW-1's DRAFT leg name landed as the contextual-walk legs; same mutation, mapping-corrected) | `TestContextualAllowlist::test_ephemeral_walkable_as_sibling_of_agents` RED; `::test_near_miss_names_stay_pruned` GREEN (the row's own restore-proof requirement) | FAILED (the just-written file invisible) | YES |
| M-TRIP-1 (the tripwire never triggers) | `TestTripwire::test_ephemeral_class_shape_triggers` + `::test_agents_literal_triggers` | both FAILED (`.agents` literal carries nothing) | YES |
| M-RECON-1 (detects, never relocates) | `TestRelocateArm::test_new_untracked_file_is_relocated` | FAILED (no `[ephemeral-reconciled]`; the file stays under `.agents/`) | YES |
| M-RECON-2 (relocates a DURABLE path) | `TestRelocateArm::test_relocation_never_touches_a_durable_path` | FAILED | YES |
| M-SETTLED-1 (the settled-index rule dropped) | `TestSettledIndexRule::test_commit_intent_paired_with_index_mutating_verb_is_refused` | FAILED (`git add -A && git commit -m x` sails through) | YES |
| M-MERGE-1 (the merge family treated as ordinary — both sites: `COMMIT_INTENT_VERBS` + `MERGE_RANGE_VERBS`) | `TestMergeFamilyRangeCheck::test_merge_no_ff_is_commit_intent` + `::test_merge_range_classified_by_name_status` | both FAILED (the hole-9 blind spot: a merge carrying the ephemeral leak proceeds) | YES |
| M-MERGE-2 (the `-- .agents/` limiter re-introduced) | `TestMergeFamilyRangeCheck::test_merge_range_with_ephemeral_first_segment_is_refused` | FAILED (an `.ephemeral` range path proceeds — the L2-trap rationale) | YES |
| M-PULL-1 (pull no longer refused) | `TestGitPullAndScope::test_git_pull_is_refused_in_a_project_checkout` | FAILED (no `PULL_FIX_LINE` in the refusal) | YES |
| M-HARD-1 (the manifest-INDEPENDENT hard rule dropped) | `TestEphemeralHardRule::test_any_ephemeral_first_segment_is_refused_regardless_of_classification` | FAILED (force-added `.ephemeral/x` passes as unmatched⇒durable) | YES |
| M-SEAM-1 (proc seam unwired) | `TestSeams::test_proc_run_seam_is_fail_closed` | FAILED (the seam allows) | YES |
| M-SEAM-2 (service_start seam unwired) | `TestSeams::test_service_start_seam_is_guarded_before_spawn` | FAILED (a detached process spawns with a refusing commit) | YES |
| M-SEAM-3 (`.ephemeral/` dropped from `DOC_PATH_DENYLIST` — actual module `daemon/services/doc_commit_service.py`) | `TestSeams::test_doc_commit_denylist_includes_ephemeral` | FAILED | YES |
| M-SEAM-4 (the argv/list form not lexed) | `TestSeams::test_bash_argv_form_is_guarded` | FAILED | YES |
| M-FAILOPEN-1 (a guard failure fails OPEN — three facets: proc seam, bash seam, guard-core git-error swallow) | `TestSeams::test_proc_run_seam_is_fail_closed` + `TestFailClosedSemantics::test_never_fail_open` | FAILED (an import error returns "allow"; a `_run_git` timeout/swallow allows) | YES |
| M-GUARD-2 (the guard blocks the giter's landing) | `TestGiterCleanTreeCriterion::test_giter_landing_path_reaches_clean` + `TestMergeFamilyRangeCheck::test_durable_only_merge_range_proceeds` | both FAILED (an empty-reviewable-delta commit refused — the landing blocked) | YES |
| M-KILL-1′ + M-GUARD-3 (one mutation, two ids: the gate consults the switch) | `TestGateArm::test_zero_turns_router_off_but_keeps_gate_enforcing` + `::test_no_value_makes_the_gate_report_only` | FAILED: "M-KILL-1' RED signature: the gate went report-only at redirect=off — it must stay ENFORCING" | YES |
| M-KILL-2 (garbage silently off) | `TestParsingTable::test_garbage_values_are_treated_as_on_with_an_error_naming_the_literal` + `::test_parsing_is_exact_match_with_no_strip_no_trim_no_coercion` | both FAILED | YES |
| M-KILL-3 (`""` treated as OFF) | `TestParsingTable::test_empty_string_is_garbage_and_treated_as_on_with_error` | FAILED | YES |
| M-SWEEP-1 (the ephemeral enumeration dropped) | `TestEphemeralEnumerationControls::test_nine_shape_ephemeral_control` RED; the tracked-side leg GREEN (the contrast IS the point) | FAILED (ephemeral census `0`; tracked census unchanged) | YES |
| M-WRITER-1 (install_audit NOT re-pointed) | `TestInstallAuditRepoint::test_install_audit_repointed_to_ephemeral` + `::test_migration_script_repointed_together` | both FAILED (the constant resolves under `.agents/`; the consumers diverge) | YES |
| M-WRITER-2 (`tool-categories.json` removed) | `TestExemptWriters::test_checkpoint_metrics_exempt_stays_committed` | FAILED (the committed artifact MISSING — every category folds into the reserved bucket) | YES |
| M-WRITER-3 (the committed allowlists snapshot re-pointed) | `TestExemptWriters::test_gen_tool_usage_allowlists_is_exempt_and_not_repointed` RED; `::test_stage_reads_survive_the_repoint` stays GREEN (it pins the `stage.sh` TEXT, not the file — 1F of the row's 2F, disclosed) | FAILED (the committed snapshot missing) | YES |
| M-JANITOR-1 (the pump ignores live-lane ownership — ownership bypass + owner-state leg suppressed) | `TestTapAndPump::test_live_lane_subtree_never_reclaimed` + `TestFiveLegs::test_ownership_unknown_refuses` | FAILED (the B-5 fixture subtree DELETED) | YES |
| M-INTERLOCK-1 (`--apply` acts at budget 0) | `TestMeasureOnlyInterlock::test_apply_refuses_while_byte_budget_is_zero` RED; `::test_measure_only_state_cannot_silently_become_armed` stays GREEN (it pins the ROW's data, mutation-independent — 1F of 2F, disclosed) | FAILED (rc≠2) | YES |
| M-EVENT-1 (an invented/reused event kind) | `TestEvents::test_only_run_residue_event_kind_is_emitted` | FAILED (the kind `test-leak` named verbatim) | YES |
| M-GITIGNORE-1 (`/.ephemeral/` removed from the real `.gitignore`) | L1 `test_leg1_check_ignore_names_rule` + L3 `test_leg3_porcelain_zero_ephemeral` | both FAILED (the rule unnamed; the canary shows as `?? .ephemeral/…`) | YES |
| M-GATE-1 (the L6 relocate/report arm dropped — final-tree mapping: the reconciler IS the stray-write gate for untracked strays) | behavior-level: `[ephemeral-reconciled] .agents/tester/RESULTS/raw/u.txt → .ephemeral/… (class=tester_results_raw)` present GREEN; under the mutation NO note and the stray stays under `.agents/` | RED YES (path+class named verbatim in the GREEN receipt) | YES |
| M-GATE-2 (the report-only arm dropped) | behavior-level: `[ephemeral-leak] .agents/tester/RESULTS/raw/m.txt is tracked and modified — relocate manually: cp … && git checkout -- …` GREEN; under the mutation NO report (the leak silent) | RED YES | YES |
| M-L2-1 (the STANDING L2 leg removed) | `test_leg2_ls_files_ephemeral_empty` | the node VANISHES from the census (8 → 7 collected) — the removal itself is the RED | YES |
| M-PROMPT-1 (a prompt names `.ephemeral` before/in-spite-of the widening) | `TestPromptRegexWidening::test_regex_widening_lands_before_any_prompt_names_ephemeral` | the row's own FIXTURE form executed on a /tmp scratch fixture (`agents/**` untouched by this lane): seeded violating line ⇒ `ORDERING VIOLATION — prompt line(s) NOT operational-exempt: [(…workflow.md, 'the mirror tree .ephemeral holds the bytes…')]` | YES |
| M-PROMPT-2 (only ONE regex widened — `CROSS_AGENT_PATH_RE` narrowed) | `TestPromptRegexWidening::test_cross_agent_path_re_ignores_ephemeral_shapes` RED; `::test_operational_agents_paths_re_accepts_ephemeral` GREEN | FAILED (`.ephemeral/coder/rule.md` flagged) | YES |
| M-LCA-1 (the lcancheck fail-set softened) | `TestLcaCensusArm::test_unclassified_path_fails_the_lcancheck_census` RED; `::test_ephemeral_mirror_classified_not_failed` GREEN | FAILED (an unknown path classifies `planning` instead of `other`) | YES |
| M-KILL-1 (RETIRED row) | — | superseded by M-KILL-1′ | — |

**Phase-5 janitor leg mutations** (M-OWN/M-LIVE/M-UNPUSH/M-CLEAN/M-REG/M-INTERLOCK) were executed and
reported in the Phase-5 cycle; M-JANITOR-1/M-INTERLOCK-1 above are the §4-row forms re-executed at
Phase 6.

## T6.3 — the receipt set (design §8.5), captured live in the run dir

1. **Simulated agent session (router fires):** `write_file` of
   `.agents/tester/RESULTS/raw/canary-20261207T164352Z-phase6.txt` (class `tester_results_nonmd`)
   → `[ephemeral] …/.agents/tester/RESULTS/raw/canary-….txt → …/.ephemeral/tester/RESULTS/raw/canary-….txt`;
   the bytes exist ONLY under the mirror; the durable path was never written; `git status
   --porcelain` carries **zero** `.ephemeral/` entries. (First canary used a dated-`.md` name —
   UNMATCHED ⇒ durable ⇒ written as-aimed: the fail-safe demonstrated by accident, then the
   ephemeral-shape canary re-run. Both receipts are in the bulk dir.)
2. **Canary + standing L2:** `git ls-files -- .ephemeral` ⇒ empty; `git check-ignore -v
   .ephemeral/probe` ⇒ `.gitignore:111:/.ephemeral/` (the anchored rule named).
3. **The commit diff excludes result files:** `git show --stat` over this lane's three commits
   (`9fa4db41c`, `ff412017d`, `b67186ca2`) ⇒ **0** RESULTS-shaped paths (this report is the ONE
   durable RESULTS commit — by construction, the receipt class).
4. **Bash reconciler receipt:** `[ephemeral-reconciled] .agents/tester/RESULTS/raw/u.txt →
   .ephemeral/tester/RESULTS/raw/u.txt  (class=tester_results_raw)` (live, scratch adopting repo);
   the report-only arm: `[ephemeral-leak] … tracked and modified — relocate manually: cp … && git
   checkout -- <path>`; on the real worktree `reconcile()` ⇒ no residue (clean).
5. **Commit-guard refusal at all four seams:** bash STRING `git add -A && git commit -m x` ⇒
   `REFUSED: commit intent paired with an index-mutating verb — stage in a separate call`; bash ARGV
   `["git","commit","-m","x",".ephemeral/foo"]` ⇒ `REFUSED: an .ephemeral path is in the command's
   pathspec — path: .ephemeral/foo — class: ephemeral — manifest=default:1.0.0+project:1.0.0`;
   `proc_run` fail-closed (`daemon.services.ephemeral_leak_gate` = None ⇒ `REFUSED: guard
   unavailable (fail-closed)`) and `service_start` guarded BEFORE spawn — both pinned by
   `TestSeams` and RED-proven under M-SEAM-1/M-SEAM-2/M-FAILOPEN-1.
6. **Allowlist arms:** `OPERATIONAL_AGENTS_PATHS_RE` accepts `.ephemeral/raw/canary.txt` (True);
   `CROSS_AGENT_PATH_RE` ignores `.ephemeral/coder/rule.md` (True); the arms pack 11/11.
7. **Credential sweep sees ephemeral:** `ephemeral_files(tmp)` ⇒ the mirror file listed;
   `scan_tree` census `ephemeral_files=1 / ephemeral_text_files=1` against `tracked=0` — the
   SECOND enumeration, source-tagged, separate counters; the module pack 38/38 includes the
   nine-shape ephemeral control + the negative control.
8. **Kill-switch table (live):** None/`"1"` ⇒ ON on; `"0"` ⇒ OFF health=off; `""`/`" 0"`/`"0.0"`/
   `false`/`off`/`yes` ⇒ **ON + garbage=True** (NO-STRIP exact-match, never silently off).
9. **Doc parity:** `_assert_parity(doc, manifest)` ⇒ PASS (8/8 legs in the registered run).
10. **Janitor measure-only (live, real tree):** `--apply` ⇒ **rc=2**, refusal
    `byte-budget-zero:measure-only-until-the-class-ruling`, `removed: []`, `events_emitted: 0`;
    measure ⇒ rc=0, census_complete=False (OI-11 — measured anyway, ownership UNKNOWN).
11. **Post-split commit-cadence claim (design §8):** the tracked tree is unchanged BY CONSTRUCTION
    (no rewrite; `9fa4db41c`…`b67186ca2` touch only code/tests/PACKS + this durable report); new
    ephemeral-shaped writes land in the mirror and never enter `git status` (receipt 1); the
    diff-shrink is a FUTURE-FLOW claim, not a stock reduction.

### The honest M3 limit (stated verbatim)

The split classifies PATHS, not VALUES: nothing in it inspects file content, so a credential or any
sensitive value inside ANY file — durable-classified or mirror-resident — is the credential sweep's
job (receipt 7), not the router's. There is NO single AFTER number for the tracked tree: the AFTER
is this behavioural receipt set plus a tracked tree unchanged by construction; the §8.4 ceiling
(≈52% of files / ≈63% of bytes candidate-ephemeral) is a labelled ESTIMATE of the future flow, and
the existing ≈7,274 committed `.agents/` files stay (R7).

## VERIFY

Mandated recipe, one file per invocation, at the tip: `test_disk_class_ephemeral.py` 44/44 ·
`test_disk_executor_family_declaration.py` 22/22 · `test_disk_class_budget.py` 45/45 ·
`test_resource_threshold_response_revision.py` 22/22 · **133 passed / 0 failed / 0 skipped**;
all eleven packs GREEN (table above). Mutations: **47 live rows executed, every named leg RED,
every restore sha-verified, every cited GREEN-after confirmed.**

**Net-new deterministic reds vs `ff412017d` (collection-vs-assertion split):** **0** — collected N =
asserted-pass N for every scoped file (133/133); 0 collection errors, 0 skips, 0 xfails; the only
working-tree delta at report time is THIS durable receipt file (the intended T6.3 commit) and the
untracked `.ephemeral/tester/RESULTS/<run>/` bulk.

**Deviations:** (1) the mutation cycles ran in-place with byte-identical sha-verified restores, not
scratch worktrees (the established Phase-5 method; the reviewer's F-1 cycle used the same form);
(2) M-PROMPT-1's fixture ran on a /tmp scratch copy because `agents/**` is frozen for this lane;
(3) four DRAFT leg names were mapping-corrected to the ACTUAL final nodes (recorded above and in
the PACKS.md block); (4) three rows report 1F-of-2F with the second cited leg disclosed
GREEN-and-why (M-WRITER-3's stage-text pin, M-INTERLOCK-1's data tripwire, M-WALK-1's
near-miss-required-green); (5) M-PARITY-1 is a self-mutation leg — its GREEN run IS the RED proof.

**Status: COMPLETE.** T6.1 committed `b67186ca2`; the mutation record + receipt set = this commit.
