# Core Mutation Matrix — occupancy-nondumpable (disk_reclaim_eligibility.py)

Pre-edit (fixed tip) sha256: 1e16f3fea525951dc04ae3b0774f056df2253fc7effe7efd4be75763a83f2e71
Restore sha256 verified after EVERY mutant: 1e16f3fea525951dc04ae3b0774f056df2253fc7effe7efd4be75763a83f2e71

Command run per mutant: PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_disk_reclaim_eligibility.py -q -p no:cacheprovider
Restore method: `cp /tmp/core.fixed-fix1 scripts/maintenance/disk_reclaim_eligibility.py` then sha256 compare (byte-exact).

| Mutant | Edit | RED test(s) | RED count |
|---|---|---|---|
| M1 | drop containment check in proof evaluation (`if False` before held_pids.append) | TestPrivilegedPidProof::test_probe_complete_inside_tree_is_held | 1 |
| M2 | treat PROOF_ERROR as cleared (append cleared, continue) | TestPrivilegedPidProof::test_proof_error_fallthrough | 1 |
| M3 | treat zero-names-pid-alive as vanished (`if False` on os.path.isdir) | TestPrivilegedPidProof::test_probe_vanished_live_pid_is_error | 1 |
| M4 | consult proof before leg_errors check (exempts readable holder) | 26 tests, incl. TestPrivilegedPidProof::test_readable_holder_not_exempted, TestOccupancyLeg::test_a_cwd_inside_the_tree_is_a_hold | 26 |
| M5 | drop unparseable-name guard in proof (`if False` on normalise check) | TestPrivilegedPidProof::test_probe_unparseable_name_unknown, TestM11LegAttribution::test_lsof_only_unknown_names_the_lsof_leg, TestProcessDomain::test_a_nul_bearing_source_is_unknown_by_the_lsof_leg | 3 |
| M6 | drop stderr check in proof parse (`if False` on err_tail) | TestPrivilegedPidProof::test_probe_warned_stderr_is_error | 1 |
| M7 | drop cgroup-exemption check in unclassified_unreadable_pids | TestPrivilegedPidProof::test_cgroup_exempt_unreadable_not_included | 1 |
| M8 | treat PROOF_VANISHED as cleared | TestPrivilegedPidProof::test_proof_vanished_clears_nothing | 1 |
| M9 | empty-path COMPLETE proof clears (`if False` on the no-paths guard) | TestPrivilegedPidProof::test_empty_complete_proof_is_unknown_not_cleared | 1 |
| M10 | disable the B1 terminal else in the proof dispatch: the `else:` branch that appends `proc:pid=<pid>;proof=<proof.source>:unrecognised-state` + the leg errors + the ruling reason is replaced by `pass`, so a proof state outside {complete, error, vanished} again falls through to NOT_HELD | TestPrivilegedPidProof::test_unrecognised_proof_state_is_unknown_never_not_held | 1 |

Result: 10/10 RED (M1–M9 re-run on the post-B1 file, M4 reproduced at 26 incl. both named tests; M10 = the new B1 pin).
