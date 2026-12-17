# Sonic Tester — close-gate-occupancy-unknown-refuse (FRESH instance)

**Verdict: TEST: PASS**

Tip under test: `ae6ee07a6` (branch `feature/close-gate-occupancy-unknown-refuse`), merged tip `9dcddac14`, base `49d92c366`. Fresh instance; tree clean at close (porcelain empty, HEAD unchanged).

## (a) Both registered pytest modules
Command: `timeout 300 .../python -m pytest tests/unit/test_retire_stage_trees.py tests/unit/test_disk_reclaim_eligibility.py -q -p no:cacheprovider`
Result: **277 passed / 0 failed** (split: 202 `test_disk_reclaim_eligibility` + 75 `test_retire_stage_trees`) — matches handoff expectation exactly.

## (b) Seam pack `test/packs/disk_auto_mgmt_seam_probes.sh`
Tip run: **7 passed / 2 failed — FAILED NODES: N2 N6** (N9 GREEN). Matches handoff expectation.
Base comparison (`git archive 49d92c366` export in /tmp, pack run from the export): **6 passed / 3 failed — FAILED NODES: N2 N6 N9**. N2/N6 fail identically at both (same failure text / reason tokens, `ownership=OWNERSHIP_UNKNOWN(census_read_incomplete)` and `proc-census telemetry: state=complete inspected=0 of=0 unreadable=0`). N9 flips red→green at tip because this lane re-pinned the N9 token pin (`unknown-held` → `occupancy=unknown` never-not-held). No new red at tip. Export removed; scratch cleaned.

## (c) Real-host dry-run (from /tmp, NEVER --apply)
Command: `cd /tmp && bash <wt>/scripts/maintenance/retire_stage_trees.sh --repo /home/nea/ensemble-src`
Result: `current=v0.32.82 rollback=v0.32.76 staged=- staged-source=journal apply=False candidates=17 keep=2 refuse=15 retire=0`, rc=0.
Occupancy distribution (run 1): **16 not-held / 1 held** (stage-v0.32.82, `lsof:pids:1129212:fd;proc:pids:1129212:fd` — a transient holder that exited before re-check; run 2: 18 not-held / 0 held, candidates=18). lsof leg complete (`state=complete source=sudo pids=289 cwd-names=289 open-names=14893 elapsed_ms=1419`); proc leg `uid=1000:scanned=282;excluded=4;vanished=0`.
First `occupancy-detail:` line verbatim:
`occupancy-detail: /home/nea/ensemble-src-wt-stage-v0.32.76 occupancy=not-held reason=lsof:no-all-uid-holder;proc:no-in-scope-holder`
ATTRIBUTED legs (lsof: + proc:) present. The single held candidate (v0.32.82) named path/pid/leg as above; pid 1129212 gone by re-check (transient, consistent with handoff risk #3).

## (d) Sensitivity
Reverted both source files to `49d92c366` (`git checkout 49d92c366 -- ...`), re-ran (a): **125 failed / 152 passed**. Restored with `git checkout HEAD -- ...`; porcelain empty; re-run (a): **277 passed**. Tree left clean.

## (e) Positive control (non-vacuity)
Flipped the union rule (UNKNOWN ⇒ clearance) in `merge_occupancy_legs`: suite went **1 failed / 276 passed** (`FAILED tests/unit/test_retire_stage_trees.py::test_a_nul_bearing_lsof_name_is_unknown_at_the_seam`). A second flip variant (HELD requires both legs) likewise produced 1 failure. Both restored; re-run (a): **277 passed**; porcelain empty. (Stronger non-vacuity proof: sensitivity §(d) with 125 failures.)

## Named cases present and passing
- Five commissioned: `test_a_cwd_inside_the_tree_is_a_hold`, `test_an_open_fd_inside_the_tree_is_a_hold`, `test_every_leg_outside_the_tree_is_not_held`, `test_a_process_running_as_another_uid_is_out_of_scope`, plus `test_occupancy_unknown_is_classified_and_does_not_refuse_the_dry_run` — PASS.
- Seven ancestor-ruling: `test_rule_1_a_cwd_at_the_filesystem_root_holds_nothing`, `test_rule_2_a_cwd_above_the_tree_holds_nothing`, `test_rule_3_a_cwd_at_the_tree_root_holds`, `test_rule_4_a_cwd_in_a_subdirectory_holds`, `test_rule_5_an_open_fd_under_the_tree_holds_with_the_cwd_elsewhere`, `test_rule_6_a_deleted_cwd_is_a_clear_not_an_unknown`, `test_rule_7_a_symlinked_path_into_the_tree_holds` — PASS.
- Cgroup: `test_the_predicate_matches_the_owner_uid_init_scope_leaf`, `test_a_v1_multiline_cgroup_with_one_line_outside_is_unknown`, `test_an_unreadable_cgroup_file_is_unknown` — PASS.
- Attribution: `test_proc_only_held_names_the_proc_leg`, `test_lsof_only_held_names_the_lsof_leg`, `test_both_legs_held_pins_the_combined_format`, `test_proc_only_unknown_names_the_proc_leg`, `test_lsof_only_unknown_names_the_lsof_leg`, `test_not_held_merged_names_both_legs` — PASS (6/6).
- Per-removal gate: `test_apply_gate_refuses_a_held_occupancy_and_the_tree_survives` (REFUSE(now-occupancy-unknown), rc=4, tree survives) — PASS.

## Static checks
- `OCCUPANCY_ANCESTOR_CWD_HOLDS`: 0 occurrences in both files. ✓
- `merge_occupancy_legs`: strict union-most-conservative-wins (HELD if either leg; UNKNOWN if either; NOT_HELD only when both complete & holder-free). ✓
- Occupancy reasons space-free (`_spacefree` at both token sites; space-free tests pass). ✓

## df delta / scratch
Before: 223342900 KB used / 17771636 KB avail. After cleanup: 222223392 KB used / 18891144 KB avail (net −1,119,508 KB used). Scratch removed: git-archive export `/tmp/sonic-closegate-base.*`, `/tmp/disk-seam-probe.*` sandboxes, `/tmp/sonic-cg-dryrun*`. Residual delta is ambient host activity (shared multi-agent host), not my scratch.

## NOT-VERIFIABLES
- Real-host `--apply` path (never run, by fence); per-removal gate proven only on synthetic fixtures + `--lsof-fixture`/`--proc-root` seams.
- lsof leg under a real root-owned capture, end-to-end (asserted via fallback unit test only).
- Live `(deleted)` cwd/fd clears (synthetic /proc fixtures only).
- `--json` field shape under a real import failure (receipt token proven).
- Maps leg guard on a live NUL/CR/LF pathname (synthetic only).
- Pack N2/N6 pre-existing reds at BASE (census fixture lacks `scope: whole-table`) — untouched by this lane.
- The lsof realpath asymmetry vs M9 §5 (flagged in handoff risk #1) is a ruling question for the front door, not a testable defect here.
- The `/proc` census was `partial` (251 unreadable, other-uid processes) on this host's run; the occupancy gate's own verdicts still reported attributed legs. Host-state-dependent per handoff risk #3.
- Tree state: HEAD `ae6ee07a6`, porcelain empty, source files byte-identical to HEAD. No commit, no stage, no bump, no registry/DB contact.
