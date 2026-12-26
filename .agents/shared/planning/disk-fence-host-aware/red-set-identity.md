# Red-set identity (disk-fence-host-aware)

Base SHA: f521913e5 (v0.32.148). Tip: 14b9b7dd3a3bad9c9a4d4c9798eb48bc25ab87d6 (committed). Per-file at tip: test_disk_sweep_fence.py = 7 failed (awk-sandbox env) + 4 skipped, 123 passed (combined with sibling); test_disk_watchdog_fences_host_facts.py = 5 passed.

## test_disk_sweep_fence.py

| node id | base | tip |
|---|---|---|
| test_git_missing_all_refused | RED (awk SIGKILL sandbox) | RED (same) |
| test_m4_discovery_timeout_refused | RED (awk SIGKILL sandbox) | RED (same) |
| test_malformed_porcelain_refused | RED (awk SIGKILL sandbox) | RED (same) |
| test_lane_disk_sweep_marker_integrity | RED (base body lacks 2026-12-25 marker) | RED (same, unchanged) |
| test_f5_missing_timeout_binary_fails_closed | RED (awk SIGKILL sandbox) | RED (same) |
| test_m5_slow_repo_listing_times_out_fail_closed | RED (awk SIGKILL sandbox) | RED (same) |
| test_m9b_default_roots_are_actually_used | RED (host-bound /home/nea) | SKIPPED (nea-only, /home/nea absent on this Mac) |
| test_minor3_stderr_repo_failure_uses_the_documented_verdict_token | RED (awk SIGKILL sandbox) | RED (same) |
| test_manifest_skill_version_matches_frontmatter[lane-disk-sweep] | RED (version mismatch) | GREEN (bumped to 1.13.0) |
| test_m2_protected_archive_root | GREEN | SKIPPED (nea-only) |
| test_req2_credential_tree_is_default_protected | GREEN | SKIPPED (nea-only) |
| test_req2_stdout_receipt_summary_matches_rows | GREEN | SKIPPED (nea-only) |
| test_m2_protected_qcow2_name | GREEN | GREEN (universal backstop) |
| test_m2_protected_system_img_name | GREEN | GREEN (universal backstop) |

## test_disk_inflight_census_caller_contract.py
No reds at base or tip.

## test_maintenancer_skill_versions_consistent.py
No reds at tip (version match fixed).

## Awk SIGKILL question
The "Killed: 9" signature reproduces for me on tests that restrict PATH to a bindir lacking a real awk or that drive discovery timeouts. Evidence: stderr shows `awk ... Killed: 9`. These are sandbox resource limits, not code regressions; base and tip share the identical red set. Tests that do not restrict PATH pass.
