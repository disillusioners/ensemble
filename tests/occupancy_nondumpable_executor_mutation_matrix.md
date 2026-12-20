# Executor Mutation Matrix — occupancy-nondumpable (retire_stage_trees.sh)

Pre-edit (fixed tip) sha256: 510f7d80a17bd0e622f5c690029c8a24e6814468cb57aa18a0b148deb70d0445
Restore sha256 verified after EVERY mutant: 510f7d80a17bd0e622f5c690029c8a24e6814468cb57aa18a0b148deb70d0445

Command run per mutant: PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_retire_stage_trees.py -k "nd_" -q -p no:cacheprovider
Restore method: `cp /tmp/exec.fixed scripts/maintenance/retire_stage_trees.sh` then sha256 compare (byte-exact).

| Mutant | Edit | RED test(s) | RED count |
|---|---|---|---|
| E1 | malformed/unreadable fixture ⇒ empty proofs (ignored) instead of a NAMED PROOF_ERROR | test_nd_proof_malformed_fixture_refuses_apply | 1 |
| E2 | run the real sudo probe under --proc-root (abstain removed from both pid_proofs and the telemetry) | test_nd_abstain_no_fixture_refuses_apply | 1 |
| E3 | default the uninstrumented proof leg to complete-outside (not-held) | test_nd_abstain_no_fixture_refuses_apply | 1 |
| E4 | drop the fixture→evaluate wiring (privileged_proofs=None) | test_nd_proof_clears_dry_run_and_removes_on_apply, test_nd_proof_held_fixture_refuses_apply, test_nd_proof_malformed_fixture_refuses_apply, test_nd_telemetry_line_present | 5 |

Result: 4/4 RED.
