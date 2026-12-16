# SONIC TEST RESULTS — close-gate-occupancy-unknown-refuse

**Verdict: TEST: PASS** (coverage/integration verdict; the handoff's Known risk #1 — the
leg is inert on this host — is an OPERATIONAL RULING, not a test defect, and is NOT
adjudicated here.)

- Task: `close-gate-occupancy-unknown-refuse`
- Worktree: `/home/nea/ensemble-src-wt-close-gate-occupancy-unknown-refuse`
- Branch: `feature/close-gate-occupancy-unknown-refuse`
- Tip: `38aa0112b` (merge chain: `650ba028e` ← `53c64b6d7` ← `b26c83261` ← `7f18f1a30`)
- Base: `f7149382f` — diff range `f7149382f..38aa0112b`
- Merged diff = 6 files, +1717/−12 (exactly the handoff's `## Files touched across modules`):
  `scripts/maintenance/disk_reclaim_eligibility.py` (+661),
  `scripts/maintenance/retire_stage_trees.sh` (+153/−2),
  `tests/unit/test_disk_reclaim_eligibility.py` (+247),
  `tests/unit/test_retire_stage_trees.py` (+414/−10),
  `docs/runbooks/stage-tree-lifecycle.md` (+63), HANDOFF.md (+191).
- Date: 2026-12-16T22:24Z → 22:42Z
- Fences honoured: NEVER `--apply`; no registry/DB contact; no stage/bump/promote; no
  commit; no pack registration edits; tracked files clean at the end.

## A. The five commissioned cases — each pinned in BOTH registered modules

| # | Commissioned case | Executor seam (`tests/unit/test_retire_stage_trees.py`) | Core (`tests/unit/test_disk_reclaim_eligibility.py::TestOccupancyLeg`) |
|---|---|---|---|
| 1 | held via cwd | `test_occupancy_held_by_a_cwd_inside_the_tree_refuses` | `test_a_cwd_inside_the_tree_is_a_hold` |
| 2 | held via an open fd | `test_occupancy_held_by_an_open_fd_inside_the_tree_refuses` | `test_an_open_fd_inside_the_tree_is_a_hold` |
| 3 | not-held | `test_occupancy_not_held_when_every_leg_resolves_outside_the_tree`, `test_occupancy_not_held_and_the_tree_retires_when_no_holder_exists` | `test_every_leg_outside_the_tree_is_not_held` |
| 4 | unknown ⇒ REFUSE | `test_occupancy_unknown_refuses_the_tree`, `test_occupancy_unknown_when_a_leg_is_unreadable_but_the_uid_is_known`, `test_apply_refuses_an_unknown_occupancy_and_the_tree_survives` | `test_an_unreadable_leg_is_unknown_never_a_clearance`, `test_an_undeterminable_uid_is_unknown` |
| 5 | other-uid ignored | `test_occupancy_ignores_a_process_running_as_another_uid` | `test_a_process_running_as_another_uid_is_out_of_scope` |

Sibling pins: mapped-file hold (`test_occupancy_held_by_a_mapped_file_inside_the_tree_refuses`,
`test_a_mapped_file_inside_the_tree_is_a_hold`), cmdline hold
(`test_a_cmdline_token_inside_the_tree_is_a_hold`), ancestor-cwd clause
(`test_occupancy_held_when_a_holder_sits_in_the_trees_parent`,
`test_a_cwd_that_is_the_trees_ancestor_is_a_hold`,
`test_the_ancestor_cwd_clause_is_a_named_constant`), vanished-leg telemetry
(`test_a_vanished_leg_is_telemetry_never_a_refusal`), self-exclusion
(`test_the_scan_cannot_hold_itself`).

No case is missing ⇒ no FAIL-level coverage gap.

## B. Pack runs

| Pack / run | Command | Result |
|---|---|---|
| Two registered pytest modules @ tip | `pytest tests/unit/test_retire_stage_trees.py tests/unit/test_disk_reclaim_eligibility.py -q -p no:cacheprovider` | **174 passed** (55.61 s) — split **56 + 118** (collect-only), exactly the handoff's expectation |
| Same modules @ BASE SOURCES (sensitivity) | `git checkout f7149382f -- scripts/maintenance/retire_stage_trees.sh scripts/maintenance/disk_reclaim_eligibility.py` then the same pytest | **23 failed / 151 passed** (59.34 s) — exactly the handoff's expectation; the red set is precisely the 11 new executor pins + 12 new core pins + the re-pinned `test_retire_payload_records_a_partial_census` |
| Same modules @ tip after restore | `git checkout HEAD -- <the two paths>` then the same pytest | **174 passed** (57.80 s) — normal path green |
| Real-host DRY-RUN (no `--apply`) | `cd /tmp && bash <wt>/scripts/maintenance/retire_stage_trees.sh --repo /home/nea/ensemble-src` | `candidates=17 keep=2 refuse=15 retire=0`; `occupancy=unknown` on **17/17**; 15 records carry the `occupancy-unknown(...)` refusal token; stderr `occupancy-census telemetry: uid=1000:scanned=278;excluded=4;vanished=0`; blind pids named: `2327019`, `2327020` |
| Seam pack `test/packs/disk_auto_mgmt_seam_probes.sh` @ TIP | `bash test/packs/disk_auto_mgmt_seam_probes.sh` | **6 passed / 3 failed — FAILED NODES: N2 N6 N9** (pre-existing; identical to base) |
| Seam pack @ BASE | same pack, run from a `git archive f7149382f` export (pack script byte-identical at base and tip — verified by `diff`) | **6 passed / 3 failed — FAILED NODES: N2 N6 N9** — IDENTICAL failure set; the only diffs are the per-run mktemp sandbox path and the fixture commit hashes |

## C. Positive control (non-vacuity) — TWO independent breaks, both RED

1. **Whole-leg removal** (base sources restored): 23 reds, listed above — every commissioned
   case's pin fails without the change.
2. **Single-site fail-open flip** (surgical, line-addressed, in
   `scripts/maintenance/disk_reclaim_eligibility.py:1850`:
   `verdict=OCCUPANCY_UNKNOWN` → `verdict=OCCUPANCY_NOT_HELD`, i.e. UNKNOWN ⇒ clearance):
   **5 failed / 169 passed** (63.34 s) — exactly the UNKNOWN⇒REFUSE guard:
   - `test_retire_stage_trees.py::test_occupancy_unknown_refuses_the_tree`
   - `test_retire_stage_trees.py::test_occupancy_unknown_when_a_leg_is_unreadable_but_the_uid_is_known`
   - `test_retire_stage_trees.py::test_retire_payload_records_a_partial_census`
   - `test_disk_reclaim_eligibility.py::TestOccupancyLeg::test_an_unreadable_leg_is_unknown_never_a_clearance`
   - `test_disk_reclaim_eligibility.py::TestOccupancyLeg::test_an_undeterminable_uid_is_unknown`

Both mutations were reverted with `git checkout HEAD -- <the two paths>`; the tree was
verified CLEAN (`git status --porcelain` empty) after each.

## D. NOT-VERIFIABLES (out of the fence / out of the commissioned scope)

1. Real-host HOLD paths — `occupancy=held` was never observed on this host (0 of 17);
   cwd/fd/maps/cmdline/ancestor-cwd HOLD paths are proven on synthetic fixtures only.
2. Real-host APPLY path — never exercised (fence: `--apply` never run against the real
   repo/host). The apply refusal is proven only on a synthetic fixture repo.
3. The occupancy leg's marginal effect under a real census — not measured (a no-census
   dry-run refuses every tree at base too, so it cannot isolate the new leg).
4. The privileged read of non-dumpable pids (the remedy for the inertness) — not
   implemented, not tested.
5. The real-install copy of the core (release payload) — not exercised.
6. The full repo suite and the other registered packs — not run (scoped by blast radius:
   two registered pytest modules + the registered seam pack).
7. The seam pack's N9 token pin — N9 expects the literal `unknown-held`; the restored
   refusal names `occupancy-unknown(...)`. The node needs a one-line re-pin by the pack's
   owner (house rule: the pack owner re-pins; the tester does not silently edit a
   registered pack's assertion).
8. The apply-mode wall clock (O(candidates × scan) ≈ 5 min per the handoff's Known risk #3)
   — not measured (measuring it requires `--apply`).
9. The ancestor-cwd clause on the real host — did not fire (no in-scope cwd covers a
   candidate tree); fixture-proven only.
10. The other-uid-ignore rule against a REAL other-uid holder inside a candidate tree —
    fixture-proven only.

## E. Operational finding carried forward (NOT a test defect)

The handoff's Known risk #1 is CONFIRMED by this run: the two in-scope, non-dumpable pids
(`2327019` `systemd --user`, `2327020` `(sd-pam)`, uid 1000) make every candidate
`occupancy=unknown` ⇒ REFUSE ⇒ `retire=0` while they live, on a host at 91–92 % disk.
The leg is implemented literally and refuses in the SAFE direction; the remedy (privileged
read of the read leg) is a RULING for the leader, not a code change for the developers.
`occupancy_reason` is also ~1551 chars on the text line (Known risk #2), as reported.
