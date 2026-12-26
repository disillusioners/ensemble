# Red-set identity — post-fix-round-1b tip

Base: `f521913e57cc0c7063c6ec2d0291e3f7aa2e9f04` (v0.32.148).
Tip: `5740cc855e3ccad6c68f2505f436d94ec462e841` (post-fix-round-1b, 15 commits after 4aa311757 — `git rev-list --count 4aa311757..5740cc855` = 15).

## Node-id table (base f521913e5 vs tip 5740cc855)

### TIP-ONLY-RED at 4aa311757 (7) → GREEN at tip
| Node | Mechanism |
|---|---|
| `tests/unit/services/disk_watchdog/test_k4a_static_pins.py::test_static_no_subprocess_or_detector_or_dsn_under_package` (B1) | `fences.py` referenced `subprocess` → removed; resolves host via `os.uname()`/`socket` |
| `tests/unit/services/disk_watchdog/test_k4a_behavioral_pins.py::test_commission_ends_with_bare_kind_token` (B2) | HOST-INDEPENDENT since round 1b: the pin resolves its OWN synthetic host facts (tmp facts file + monkeypatch env + a fences-module reload restored in the fixture teardown) and asserts the SYNTHETIC protected path really occurs in the commission — the Mac-literal branch is gone |
| `tests/unit/services/disk_watchdog/test_skill_head_guard.py::test_repo_file_export_pin` (B3) | pin bumped 1.12.0 → 1.13.0 |
| `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py::test_mutant_restoring_retired_line_goes_red` (B6) | HOST-INDEPENDENT since round 1b: the retired line is built from the SYNTHETIC protected path (the resolver is CALLED — `resolve_host_facts()` + `_parse_host_facts()`; the import-time `NEVER_RECLAIMABLE` snapshot is never used) |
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
- Chain test `test_r6_host_resolution_chain_hostname_failure_unresolved`: introduced red in `1f786d15e` (setdefault pin defeated premise), fixed in `c635dc251`.
- 3 nea-host-only skips remain (protected paths absent on Mac; @_nea_only count = 3 — SKIPPED at `tests/unit/test_disk_sweep_fence.py:672`, `:1443`, `:1596`).

## FIX ROUND 1b — what landed, and how it was measured

### MUST 1 — F-11 hermeticity (`tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py`)
Both collection-time `os.environ.setdefault("DISK_SWEEP_FENCE_HOST","mac")` sites are GONE (module level and inside `_fence_text()`); the module is no longer reloaded at import time. The protected path under test now comes from a SYNTHETIC host-facts record built in the `synthetic_host` fixture (`host testhost` + `protected testhost <tmp>/reclaim-archive` + `root testhost <tmp>`), with `DISK_SWEEP_FENCE_HOST` / `DISK_SWEEP_FENCE_HOST_FACTS` set through monkeypatch (restored on teardown) and the fences module reloaded on the ambient env in the teardown, so the session's module state is unchanged.

The expected archive path is derived by CALLING the resolver: `resolve_host_facts(host)` decides that the host facts resolve, `_parse_host_facts(host)` yields the protected list; the import-time `NEVER_RECLAIMABLE` snapshot is never used. An EMPTY protected set FAILS the pin (status `empty` → the non-empty assertion fires), so no shape assertion can pass vacuously. The skill-text pins use the HOST-INDEPENDENT shapes (anchored on the archive DIRECTORY NAME) and carry a positive control (the shapes must match the retired line), so their green "no match" is a real negative.

Measured: `7 passed` under each of three ambient environments — default, `DISK_SWEEP_FENCE_HOST=nea`, `DISK_SWEEP_FENCE_HOST=some-other-host-xyz-999`, plus a bogus `DISK_SWEEP_FENCE_HOST_FACTS=/nonexistent/facts`. Module restore measured byte-identical (`FENCE_TEXT` sha256 `0bb918c02e6d` before and after the fixture).

### MUST 2 — the (c) window scan targets the RESOLVED subtree (`scripts/maintenance/disk_sweep_fence.sh`)
A candidate whose `..` CROSSES a SYMLINK resolves to a DIFFERENT subtree than its lexical form (the kernel follows the symlink BEFORE it applies `..`; `_normlex` pops `..` textually), so the subtree a sweep would really touch is the RESOLVED one — the old code scanned the LEXICAL subtree and could MISS an in-window entry (fail-open direction).

Fix: the RESOLVED candidate is passed into `_is_live_commission` at BOTH call sites (`--classify` and `--actions-lines`, identical arguments), and the (c) scan targets the RESOLVED subtree; the (a) family match and the (b) name-mate check are evaluated against BOTH forms, so nothing that used to be kept is now dropped (fail-safe direction).

New pins: `tests/unit/test_disk_sweep_fence.py::test_r6_fence4_c_symlink_dotdot_scans_the_resolved_subtree` and `::test_r6_fence4_c_symlink_dotdot_actions_lines_scans_the_resolved_subtree`. Fixture: `live/alias -> ../other/real`, candidate written as `<root>/live/alias/../scratch`; the lexical subtree holds only an OUT-of-window entry, the RESOLVED subtree holds the in-window one. MUTATION PROVEN: against the pre-fix script (blob sha256 `25f0a1420cde8b5e7805a04d45cca3d923ddd5051b7ea11aead7b070012f068a`) BOTH new pins go RED (`2 failed, 110 deselected in 0.77s`); against the tip script (blob sha256 `d66704eabaaa68835334f908ca0810aefab6d020981091cfc9250618336f2ef1`) both are GREEN.

### SHOULD 4 / 5 / 6 (same round, same files)
- Item 20 (`set --` save/restore): the facts parser tokenises records with `set --`; the positional parameters are now SAVED and RESTORED around the parser (fully quoted round trip — a path with a space survives). `sh -n` / `dash -n` / `bash -n` all green.
- Item 15 (host-independent k4a pin): `test_commission_ends_with_bare_kind_token` no longer rides a Mac literal; it asserts the SYNTHETIC protected path really occurs in the commission.
- Help arm label `(c)` → `(a)` for `live_commission_family`; the bare `live_commission` reason is listed in the REFUSAL SHAPES block (it is emitted at the two call sites).
- `tests/unit/test_disk_sweep_host_facts_parity.py`: the unused `import os` is gone and `_run_py` takes `monkeypatch` as a REQUIRED parameter.
- `tests/unit/test_disk_sweep_fence.py`: the duplicated assert block is gone.
- `verify-apply-step.sh`: the self-test no longer leaks its temp dir (the old `set -euo pipefail` aborted at the expected python exit 1 BEFORE `rm -rf "$tmpdir"` ran — measured +1 leaked tmpdir, 236→237; the fixed script leaks none, 236→236) and still exits 1.

### Re-measured legs at this tip (verbatim summary lines)
- Targeted command (`-k "r6 or live_commission or parity or receipt or help"`, 4 files): `47 passed, 95 deselected in 11.95s`. NOTE: that `-k` expression deselects the reclaim and the k4a files ENTIRELY (none of their test names carries one of those keywords), so their nodes were run explicitly: `3 passed in 0.31s` for `test_mutant_restoring_retired_line_goes_red`, `test_fence_text_has_no_same_fs_archive_instruction` and `test_commission_ends_with_bare_kind_token`.
- The same 4 files with NO `-k` filter: `1 failed, 138 passed, 3 skipped in 32.95s` — the single failure is the base-identical residual `test_lane_disk_sweep_marker_integrity`.
- `tests/unit/test_disk_sweep_fence.py` alone: `1 failed, 108 passed, 3 skipped in 30.66s` (same residual).
- The doc's other reported legs (B1/B3/B4/B5/B7 + the 2 base-only reds): `2 failed, 7 passed in 1.23s` — the 2 failures are the Br14 interpreter reds above (base-identical).
- The residuals re-measured (6 M2 legs + chain test + marker-integrity + packs rows): `2 failed, 7 passed in 10.22s` — the 2 failures are the documented base-identical residuals.

## M1 full explanation
macOS platform-signed binaries (`awk`, `tr`, `sed`, …) are SIGKILLed when exec'd from a non-canonical path (minimal repro `cp /usr/bin/awk $TD/awk; … | $TD/awk` → `Killed: 9`, rc 137; `codesign -dv` → Platform identifier). `tr` dying empties the candidate set (`CANDIDATES=$(tr -d '\r' …)`) → empty-candidate-set refusal (exit 3). This is environmental (does not exist on Linux/nea). G-B(i) replaced byte-copies with `os.symlink` to canonical paths, curing all 6 nodes.
