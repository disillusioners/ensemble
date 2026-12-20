# Executor Mutation Matrix — occupancy-nondumpable (retire_stage_trees.sh)

Pre-edit (fixed tip) sha256: ee17e9fd50675b06ff11e53d9e2b47c033aa99986c2cda53e5aeecad8479f972
Restore sha256 verified after EVERY mutant: ee17e9fd50675b06ff11e53d9e2b47c033aa99986c2cda53e5aeecad8479f972

Command run per mutant: PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_retire_stage_trees.py -k "nd_" -q -p no:cacheprovider
Restore method: `cp /tmp/exec.fixed-fix1 scripts/maintenance/retire_stage_trees.sh` then sha256 compare (byte-exact).

| Mutant | Edit | RED test(s) | RED count |
|---|---|---|---|
| E1 | the file-error branch of the pid-probe fixture loader yields EMPTY proofs: inside `pid_proofs()`, the per-pid named-error assignment in the `if file_err is not None:` loop — `proofs[pid] = PrivilegedPidProof(pid=pid, state=PROOF_ERROR, source="fixture", error=file_err)` — is replaced by `pass`, so `proofs` stays `{}` (a malformed/unreadable fixture is ignored, not a NAMED PROOF_ERROR). NOT a broader edit: the well-formed-JSON path (`parse_pid_probe`), the non-Mapping payload path and the missing-fixture path are untouched | test_nd_proof_malformed_fixture_refuses_apply | 1 |
| E2 | remove the `proc_root != "/proc"` abstain at BOTH sites so the real sudo probe path is taken under `--proc-root`: (i) the `pid_proofs()` participation check — the whole `# (c) proc_root != /proc ⇒ abstain` block (`if proc_root != "/proc" and not pid_probe_fixture_arg:` … `return {}`) is deleted — AND (ii) the `pid_probe_telemetry()` abstain branch — `if proc_root != "/proc" and not pid_probe_fixture_arg: return "state=abstained(reason=proc-root-test-seam)"` is deleted. Removing ONLY the `pid_proofs()` site yields 0 RED (the telemetry still abstains, so the pin's telemetry assert still passes); removing ONLY the telemetry site yields 1 RED from the SAME test (the probe path still abstains, so the rc/survival asserts pass — only the telemetry assert fails) | test_nd_abstain_no_fixture_refuses_apply | 1 |
| E3 | default the uninstrumented proof leg to complete-outside (not-held) | test_nd_abstain_no_fixture_refuses_apply | 1 |
| E4 | drop the fixture→evaluate wiring (privileged_proofs=None) | test_nd_proof_clears_dry_run_and_removes_on_apply, test_nd_proof_held_fixture_refuses_apply, test_nd_proof_malformed_fixture_refuses_apply, test_nd_telemetry_line_present | 5 |

Result: 4/4 RED.
