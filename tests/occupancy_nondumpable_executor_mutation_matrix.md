# Executor Mutation Matrix — occupancy-nondumpable (retire_stage_trees.sh)

Pre-edit (post-implementation) sha256: 3dbedfb3b851f1a114b168690cc559912312b01a7fce18b677ed1f783ef0c043
Restore sha256 verified after each mutant: 3dbedfb3b851f1a114b168690cc559912312b01a7fce18b677ed1f783ef0c043

Command run per mutant: PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_retire_stage_trees.py -k "nd_" -q -p no:cacheprovider

| Mutant | Edit | RED test(s) | RED count |
|---|---|---|---|
| E1 | malformed fixture JSON ⇒ empty proofs (ignored) instead of ERROR | test_nd_proof_malformed_fixture_refuses_apply | 1 |
| E2 | run the real sudo probe under --proc-root (abstain removed) | test_nd_abstain_no_fixture_refuses_apply | 1 |
| E3 | default the uninstrumented proof leg to not-held | test_nd_abstain_no_fixture_refuses_apply | 1 |
| E4 | drop the fixture→evaluate wiring (proofs never passed) | test_nd_proof_clears_dry_run_and_removes_on_apply | 1 |

All mutants restored with `cp /tmp/exec.before`; sha256 verified byte-exact after each.
