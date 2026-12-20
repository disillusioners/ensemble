# Core Mutation Matrix — occupancy-nondumpable (disk_reclaim_eligibility.py)

Pre-edit (post-implementation) sha256: 9496c7159c061afd39af74c97c081bdce5381261dcf230018a9953e57149afaf
Restore sha256 verified after each mutant: 9496c7159c061afd39af74c97c081bdce5381261dcf230018a9953e57149afaf

Command run per mutant: PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_disk_reclaim_eligibility.py -q -p no:cacheprovider

| Mutant | Edit | RED test(s) | RED count |
|---|---|---|---|
| M1 | drop containment check in proof evaluation (`if False` before held_pids.append) | TestPrivilegedPidProof::test_probe_complete_inside_tree_is_held | 1 |
| M2 | treat PROOF_ERROR as cleared | TestPrivilegedPidProof::test_proof_error_fallthrough | 1 |
| M3 | treat zero-names-pid-alive as vanished (`if False` on os.path.isdir) | TestPrivilegedPidProof::test_probe_vanished_live_pid_is_error | 1 |
| M4 | consult proof before leg_errors check (exempts readable holder) | TestPrivilegedPidProof::test_readable_holder_not_exempted (+ 25 others) | 26 |
| M5 | drop unparseable-name guard in proof (`if False` on normalise check) | TestPrivilegedPidProof::test_probe_unparseable_name_unknown (+2) | 3 |
| M6 | drop stderr check in proof parse (`if False` on err_tail) | TestPrivilegedPidProof::test_probe_warned_stderr_is_error | 1 |
| M7 | drop cgroup-exemption check in unclassified_unreadable_pids | TestPrivilegedPidProof::test_cgroup_exempt_unreadable_not_included | 1 |
| M8 | treat PROOF_VANISHED as cleared (append cleared, continue) | TestPrivilegedPidProof::test_proof_vanished_clears_nothing | 1 |

All mutants restored with `cp /tmp/core.before`; sha256 verified byte-exact after each.
