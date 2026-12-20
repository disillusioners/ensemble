# SONIC RE-VERIFY RESULTS — occupancy-nondumpable-classify (fix round 1)

- Verdict: **TEST: PASS**
- Tip: `481893f1213e5d37b089a712622617135df938a7` (= tag v0.32.111, peeled)
- Worktree: `/home/nea/ensemble-src-wt-sonic-reverify-occupancy` (fresh detached worktree at the tip; NOT the G3 stage tree)
- Venv: `/home/nea/ensemble-src/.venv` (read-only use)
- Date: 2026-12-20

## 1. Merged-tree suite

Command (rc=0):
```
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest \
  tests/unit/test_disk_reclaim_eligibility.py tests/unit/test_retire_stage_trees.py \
  tests/unit/test_stage_tree_lifecycle_docs.py tests/unit/test_packs_row_citations.py \
  -q -p no:cacheprovider --deselect tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary
```
Result: **373 passed, 1 deselected** (109.56 s).
Per-file collection: core 246, executor 96 (incl. 1 deselected), docs 29, packs 3 = **374 collected**.
Matches the HANDOFF's measured numbers exactly.

Pre-existing red, attributed: `tests/unit/test_persona_neutrality.py::test_the_shipped_trees_carry_no_persona_lore_titles`
fails (1 failed). The file and the cited offender `tests/unit/tools/test_scheduling_cancel_system_owned.py`
are byte-identical `c7658a5ee..481893f12`; the ledger row exists in `.agents/tester/QUARANTINE.md`
(ephemeral-split lane house pack, base-identical). Every one of the 7 files this commission delta
touched that also carries lore-token hits has the SAME hit count at base and tip. NOT counted against
the lane. (Attributed by byte-identity + ledger, not re-executed on a base checkout.)

## 2. Sensitivity (mutation matrices) — both re-run on the fixed tip

Core (10 mutants, matrix file `tests/occupancy_nondumpable_core_mutation_matrix.md`), each byte-exact restored:
M1 1 RED (test_probe_complete_inside_tree_is_held) · M2 1 RED (test_proof_error_fallthrough) ·
M3 1 RED (test_probe_vanished_live_pid_is_error) · M4 26 RED · M5 3 RED · M6 1 RED (test_probe_warned_stderr_is_error) ·
M7 1 RED (test_cgroup_exempt_unreadable_not_included) · M8 1 RED (test_proof_vanished_clears_nothing) ·
M9 1 RED (test_empty_complete_proof_is_unknown_not_cleared) ·
**M10 1 RED (test_unrecognised_proof_state_is_unknown_never_not_held)** — the B1 pin goes RED on the terminal-else removal, as required.
=> **10/10 RED**.

Executor (`-k nd_`), each byte-exact restored:
E1 1 RED (test_nd_proof_malformed_fixture_refuses_apply) · E2 1 RED (test_nd_abstain_no_fixture_refuses_apply) ·
E3 1 RED (test_nd_abstain_no_fixture_refuses_apply) · E4 **6 RED** (recorded 5 in the matrix; the N1 pin joins the red set
post-N1 — the under-count the coder disclosed) => **4/4 RED**.

Post-matrix state: `grep -c MUTANT` = 0 / 0; payload shas
`1e16f3fea525951dc04ae3b0774f056df2253fc7effe7efd4be75763a83f2e71` (core) and
`ee17e9fd50675b06ff11e53d9e2b47c033aa99986c2cda53e5aeecad8479f972` (executor), byte-exact.

## 3. New pins

- `TestPrivilegedPidProof::test_unrecognised_proof_state_is_unknown_never_not_held` (B1): 1 passed
- `test_nd_telemetry_held_accumulates_across_trees` (N1): 1 passed
- `-k nd_` subset (the fail-closed seam legs incl. outside-candidate ⇒ removed on --apply, fd INSIDE ⇒ REFUSE rc=4 + tree survives,
  malformed/missing fixture ⇒ REFUSE, abstain under --proc-root without fixture ⇒ REFUSE): **29 passed, 67 deselected**

## 4. Real-host read-only dry-run (NO --apply)

Inputs: incident evidence `60-run2-census.json` + `60-run2-instance-status.json`; `--current v0.32.109 --rollback v0.32.103`.
Merged tip, twice: rc=0 both, stdout **byte-identical** (`cmp`).
`candidates=17 keep=3 refuse=11 retire=3` (keep = current v0.32.109-qa + staged v0.32.110 + staged v0.32.111).
The three RETIRE trees (104-qa, .106, .107) each read `occupancy=not-held reason=lsof:no-all-uid-holder;proc:no-in-scope-holder;proc:cleared:pid=1007394:leg=sudo-lsof-p`.
Telemetry: `state=complete(source=sudo;probed=1;cleared=1;held=0;error=0;vanished=0;elapsed_ms=66/67)`.
Staged copy v0.32.111 (read-only), twice: rc=0, stdout byte-identical, same partition/telemetry.
Live gpg-agent pid 1007394 present throughout; never stopped/restarted.

## 5. Positive control

The OLD instrument (`releases/v0.32.109/scripts/maintenance/retire_stage_trees.sh`), same inputs, same live gpg-agent:
the same three trees read `occupancy=unknown` with the four `PermissionError` legs. The fixed tip flips exactly those to
`not-held … proc:cleared:pid=1007394`. The instrument change demonstrably has effect in the intended direction.

## 6. Staged payload

`releases/v0.32.111/scripts/maintenance/`: core `1e16f3fe…e71`, executor `ee17e9fd…972` — equal to the expected shas and to the merged tip; `--pid-probe-fixture` present.

## NOT-VERIFIABLES

- Real `--apply` on the real host (fenced): NOT run. Apply-mode behaviour is proven only via the `--proc-root` + `--pid-probe-fixture` seam.
- A REAL non-dumpable process inside pytest: the leg shape is modelled (chmod-000 fd dir + comm + cgroup); the real path is evidenced only by the read-only host dry-run above.
- The real sudo probe's ERROR branches on the host (timeout / rc≥2 / refusal): the host's sudo is NOPASSWD, so they are exercised only via fake run_capture / fixture error states.
- The B1 terminal-else branch: reachable only by a hand-built out-of-vocabulary proof state (no in-module producer emits one) — pinned by test + M10 only.
- Full-repo suite: not run (blast-radius scoping); only the four named files + the nd_ subset + the two pins.
- No promotion/tag verification: v0.32.111 is stage only; promote is the ceremony lane's.
