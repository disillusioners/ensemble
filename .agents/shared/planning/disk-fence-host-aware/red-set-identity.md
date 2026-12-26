# Red-set identity — post-fix-round-1 tip

Base: `f521913e57cc0c7063c6ec2d0291e3f7aa2e9f04` (v0.32.148).
Tip: `1267f9da24e822c1530101c7dac521613d0aeab9` (post-fix-round-1, 10 commits after 4aa311757).

## Node-id table (base f521913e5 vs tip 37cdfa2c7)

### TIP-ONLY-RED at 4aa311757 (7) → GREEN at tip
| Node | Mechanism |
|---|---|
| `tests/unit/services/disk_watchdog/test_k4a_static_pins.py::test_static_no_subprocess_or_detector_or_dsn_under_package` (B1) | `fences.py` referenced `subprocess` → removed; resolves host via `os.uname()`/`socket` |
| `tests/unit/services/disk_watchdog/test_k4a_behavioral_pins.py::test_commission_ends_with_bare_kind_token` (B2) | pinned host=nea so FENCE_TEXT contains `/home/nea/reclaim-archive`; tail assertion holds |
| `tests/unit/services/disk_watchdog/test_skill_head_guard.py::test_repo_file_export_pin` (B3) | pin bumped 1.12.0 → 1.13.0 |
| `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py::test_mutant_restoring_retired_line_goes_red` (B6) | RETIRED_LINE derived from host-resolved ARCHIVE_PATH |
| `tests/unit/test_maintenance_acceptance_map.py::TestP3DiskLaneFenceRecipe::test_disk_lane_body_carries_the_four_fences` (B4) | pin marker updated to "Live-commission hard-keep" |
| `tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_no_forbidden_system_tokens[lane-disk-sweep.md]` (B5) | removed `daemon/` path token from prose |
| `tests/unit/test_disk_watchdog_fences_host_facts.py::test_actuation_guard_fail_closed_on_import_error` (B7) | hermetic sys.modules monkeypatch + `asyncio.run` |

### 6 M2 regressions (RED at 4aa311757 on an M1-free host → GREEN at tip)
- `tests/unit/test_disk_sweep_fence.py::test_git_missing_all_refused`
- `tests/unit/test_disk_sweep_fence.py::test_m4_discovery_timeout_refused`
- `tests/unit/test_disk_sweep_fence.py::test_malformed_porcelain_refused`
- `tests/unit/test_disk_sweep_fence.py::test_f5_missing_timeout_binary_fails_closed`
- `tests/unit/test_disk_sweep_fence.py::test_m5_slow_repo_listing_times_out_fail_closed`
- `tests/unit/test_disk_sweep_fence.py::test_minor3_stderr_repo_failure_uses_the_documented_verdict_token`

Mechanism: at 4aa311757 the new `REFUSED_HOST_UNRESOLVED` gate outranked enumeration-error verdicts; fixtures had no hostname and `_base_env` set none → `HOST_FACTS_STATUS=unresolved` → `REFUSED_HOST_UNRESOLVED` masked the `REFUSED_ENUMERATION_ERROR` verdicts. Fix: `_base_env` pins `DISK_SWEEP_FENCE_HOST=mac` + `DISK_SWEEP_FENCE_HOST_FACTS` to the repo facts file and scrubs all new env knobs. Additionally the fixtures byte-copied platform-signed `awk`/`tr` into a fake bindir; macOS SIGKILLs copies from non-canonical paths (M1). Changing the fixture builder to `os.symlink` (G-B(i)) cured all 6 nodes (now GREEN).

### 2 base-only reds turned green at tip (unexplained at base, improvements)
- `tests/unit/agents/test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched`
- `tests/unit/tools/test_pointer_alias_remedy_path.py::test_pre_fix_lib_sh_warn_is_rejected_by_the_resolver`

### Br14 (acceptance map) — base-identical reds
- `tests/unit/test_maintenance_acceptance_map.py::TestBr14RunIdAuthority::test_br14_run_token_reuse_survives_a_re_mint`
- `tests/unit/test_maintenance_acceptance_map.py::TestBr14RunIdAuthority::test_br14_the_run_id_mint_uses_the_named_interpreter`
Cause: interpreter pin (`/home/nea/ensemble-src/.venv/bin/python` vs the bare interpreter); base-identical, not lane-caused.

### Residuals at tip (base-identical/environmental, non-blocking)
- `tests/unit/test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity` — requires a `<!-- BEGIN ADDED 2026-12-25 -->` block that base lacks; per adjudication, not fabricated; left red.
- `tests/unit/test_packs_row_citations.py::test_packs_fence_row_cites_only_existing_nodes` — pre-existing red (PACKS.md cites `disk_class_tmp_unattended.py`); lane-unchanged.
- Chain test `test_r6_host_resolution_chain_hostname_failure_unresolved`: introduced red in `1f786d15e` (setdefault pin defeated premise), fixed in this pass (`c635dc251`).
- 3 nea-host-only skips remain (protected paths absent on Mac; @_nea_only count = 3).

## M1 full explanation
macOS platform-signed binaries (`awk`, `tr`, `sed`, …) are SIGKILLed when exec'd from a non-canonical path (minimal repro `cp /usr/bin/awk $TD/awk; … | $TD/awk` → `Killed: 9`, rc 137; `codesign -dv` → Platform identifier). `tr` dying empties the candidate set (`CANDIDATES=$(tr -d '\r' …)`) → empty-candidate-set refusal (exit 3). This is environmental (does not exist on Linux/nea). G-B(i) replaced byte-copies with `os.symlink` to canonical paths, curing all 6 nodes.
