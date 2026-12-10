HANDOFF_PATH = .agents/shared/planning/sonic-team/fake-home-reclaim/HANDOFF.md

# HANDOFF — fake-home-reclaim (Emperor's direct order 2026-12-10T03:1xZ)

Commission: **Part 1** — reclaim exactly nine orphaned fake HOMEs (executed FIRST and ALONE; receipt `part1-receipt.md`, commit `984914ba6`, df −4,841,320,448 B, 9/9 REMOVED, 0 exclusions). **Part 2** — root-cause fix: pin the toolchain caches in every harness that sets a fake HOME. Release choreography per front-door directive: commit on the integration branch ONLY — no push / tag / stage (Ari merges to origin/latest, cuts the release, promotes). **Revision wave 1** (review `NEEDS-REVISION` on `1bc895f11`): all four findings fixed — see "Revision wave" below.

## Files touched across modules

Part 2 — **147 harness files** (63 .sh, 84 .py), +431/−29; every deletion is a line-rewrite that appends pins to an existing command/dict/docstring line (token-level audit; benign quote/brace-move artifacts inspected directly).

**Wave 1 (original 102):**
- **fhr-m1 — evidence harnesses (9):** boot_rogue_mirror.sh · p9/run-smoke.sh · plane-pm-smoke setup_leg.sh + boot_leg.sh · plane-pm-tier2 run_shard.sh · views-session-bypass cells/lib.sh · rekill2/rk_lib.sh · reprobe/rp_lib.sh · skill-capture boot_v2.sh
- **fhr-m2 — raw drivers + planning scratch (8):** fm4a_driver.py · driver-fmwt.sh · leg1_fence_copy.sh · leg1_ladder_baseline_copy.sh · driver2.sh · aggregate.py · central-metrics p3-scratch adjudicate_diff_ids.py + prove_grouping_signature.py
- **fhr-m3 — helpers + boot_smoke + tests/packs (12):** scripts/upgrade/boot_smoke.sh · tests/upgrade_test_lib.sh · tests/helpers/preflight_pack_common.sh + soak_gate_pack_common.sh · tests/packs/dbpool_collected_fence.sh · dbpool_gate_ladder.sh · promote_handback_halt_gate_legs_test.sh · release_retention_eviction_pack.sh · sched_fire_watch_acceptance.sh · sched_fire_watch_pg_acceptance.sh · promote_soak_grace_burst_test.sh · soak_gate_mcp_warmup_acceptance.sh
- **fhr-m4 — test/packs (14):** ari_managing_empyrea · hard_reboot_drill_e2e · image_gen_lane_a · memoir_boot_smoke · memoir_w8_boot_abort · mission_retire_writer_pg · skill_id_verbatim_contract · skill_keeper_confinement_behavioral · skill_keeper_read_scope · skill_sink_class_containment · skill_tools_display_hygiene · skill_tools_surface · sonic_instances_list_anchor_family · sonic_instances_list_anchor_param (all `_test.sh`/`.sh` under test/packs/)
- **fhr-m5 — tests/*.sh + drills (9):** test_agent_restart_sim.sh · test_dev_sh_exit_trap_scope.sh · test_journal_splice.sh · test_release_journal.sh · test_promote_plugin_staleness.sh · test_guidelines_payload.sh · test_launcher.sh · test_install_root_layer1.sh · test/drills/post_restart_arm_notify_drill.sh
- **fhr-m6 — py integration/postgres/support/mocks (12):** tests/support/mcp_warmup_probe.py · tests/integration/test_checkpoint_pool_burst_shapes.py · test_checkpoint_pool_ghost_waiters.py · test_db_pool_idle_in_transaction_guard.py · test_dbpool_churn_census.py · test_dbpool_deferred_report_reconcile_pg.py · test_dbpool_probe_bound_pg.py · test_mcp_degrade_alone.py · tests/postgres/test_dbpool_mission_mint_pg.py · test_dbpool_probe_starvation_pg.py · test_dbpool_wedge_capture_pg.py · tests/mocks/upgrade_tools_live_safety_mock.py
- **fhr-m7 — py dbpool unit + splice helper (18):** 17× tests/unit/tools/test_dbpool_*.py + tests/unit/tools/test_upgrade_splice_helper.py
- **fhr-m8 — py unit rest (20):** tests/unit/agents/test_aegis_security_family.py · tests/test_charter_mermaid_probe_posix.py · test_charter_render_capture.py · test_custom_agent_lifecycle.py · 6× tests/test_resource_*.py · tests/unit/routers/test_resources_{anomalies,traceback}.py · tests/unit/services/test_resource_{anomaly,traceback}.py · tests/unit/test_disk_sweep_fence.py · test_makefile_install_guard.py · test_run_disk_inflight_detector_wrapper.py · test_stop_ensemble_default_guard.py

**Revision wave (45 new + 2 in-place fixes):**
- **fhr-f1 — shell stragglers (15):** .agents/coder/RESULTS/2026-11-22-flipprep-mutations/f2/f2_boot.sh · test/packs/drill_ledger_unit_test.sh · upgrade_alerting_unit_test.sh · tests/packs/preflight_ceremony_readiness_test.sh · preflight_watchdog_test.sh · promote_soak_fail_fast_integration_test.sh · promote_soak_never_green_test.sh · tests/test_adopt_unit.sh · test_deploy.sh · test_promote_launchd_survivorship.sh · test_stage_freshness_guard.sh · test_stage_plugins_tree.sh · test_supervision_e2e.sh · test_supervision_journal.sh · test_watchdog_watcher.sh
- **fhr-f2 — py env-dicts + docstrings (19):** .agents/tester/harness/eventloop-phase0/child.py · .agents/tester/RESULTS/2026-11-30-token-cost-phase1{a,b}-verification/probes/G5_truth_table_driver.py · tests/helpers/preflight_ceremony_probe.py · tests/support/wedge_smoke.py · tests/unit/test_disk_class_ephemeral.py · test_stage_ephemeral_tracked_leg.py · test_worktree_retire.py · tests/unit/tools/test_ephemeral_bash_reconciler.py · test_ephemeral_consolidated_fixes.py · test_git_commit_guard_{agents_classification,delta_parser,probe_failclosed,staging_verbs}.py · test_promote_launchd_survivorship_python.py · test_upgrade_install_root_layer1.py · test_upgrade_journal.py · test_upgrade_preflight_daemon_side.py · test_upgrade_tools.py
- **fhr-f3 — monkeypatch family (11):** tests/helpers/nestops_pg_fixtures.py · ram_guard_fence.py · tests/test_workspace_guard.py · tests/tools/test_bash_secret_env.py · test_proc_secret_env.py · tests/unit/services/test_long_tool_nudge_secret_typed_args.py · tests/unit/test_disk_inflight_detector.py · test_disk_inflight_detector_degraded_measurement.py · test_disk_velocity.py · test_maintenance_task_ledger_cli.py · test_vscode_server_manager.py
- **In-place fixes:** tests/test_release_journal.sh (m5 revision) · tests/mocks/upgrade_tools_live_safety_mock.py (m6 revision)

**Planning artifacts on this branch:** part1-manifest.md, part1-CMDS.log (gitignored), part1-REFUSALS.log (gitignored), part1-receipt.md, part1-lsof-snapshot.txt, part1-worktree-registry-snapshot.txt, briefs/*.md, part2-measure.sh, part2-measure-v2.sh, part2-measurement.md, part2-measurement.log (gitignored).

## What changed

- **Every fake-HOME establishment point in the 147-file harness census now pins GOMODCACHE=/home/nea/go/pkg/mod and GOCACHE=/home/nea/.cache/go-build** (PIP_CACHE_DIR/UV_CACHE_DIR where pip/uv run). Census scope: shell `export HOME` / per-command `HOME=` / `env -i HOME=` / sourced-helper exports / Python env dicts / `os.environ` + `monkeypatch.setenv("HOME")` setters / documented house run-forms. All pins are **literal `/home/nea` paths** — no TRUE_HOME-derived form was used anywhere (the earlier handoff statement claiming one for tests/upgrade_test_lib.sh was wrong and is corrected here).
- **Reachability rule enforced:** pins live INSIDE every `env -i` and every freshly built env dict that carries a HOME (exported pins do not survive `env -i` / `env=env` dicts / scrub lists). Full-population sweep: zero `env -i` gaps; no `env -u`/scrub unsets the cache vars.
- **Documented census exclusions** (each with evidence in the module reports): production code (`daemon/`, non-harness `scripts/`) — scope fence; real-HOME passthroughs (`os.environ.get("HOME")`, `HOME="${HOME:-}"`, `HOME=/home/nea` literals); test-data strings (`env -i systemd-run …` as argv fixtures); comment-only files; helper-covered consumers (inherited exported pins — verified in the merged tree); the makefile guard's two deliberate `HOME=""` negative-control legs; the four `build_service_argv` **input** dicts in test_upgrade_install_root_layer1.py (in-process argv-builder test data — pinning would alter the argv under test and diverge from the production executor env).
- HOME stays the fake dir; no other env var, escape guard, fence, or cleanup logic changed. GOMODCACHE/GOCACHE appeared NOWHERE in the repo at base (674c0bdd).
- **Part 1 (landed first on this branch, before any Part 2 edit):** nine orphaned fake HOMEs removed; per-path verdicts, df before→after, and the df-delta vs per-path-sum explanation in `part1-receipt.md`.

## Revision wave (review NEEDS-REVISION on 1bc895f11 — one fix attempt, all four findings)

1. **FIXED — finding 1 (env -i scrub):** m5 bounce; pins INSIDE both `env -i` stage.sh calls in tests/test_release_journal.sh (18a EMPTY_HOME ~L3141, 18b FAKE_HOME ~L3170); whole-file sweep found no other HOME-carrying scrub builder. Merged `74e8df822`.
2. **FIXED — finding 2 (fresh env dict):** m6 bounce; GOMODCACHE/GOCACHE keys added to the `run_shell()` dict carrying `"HOME": str(PARITY_HOME)` (tests/mocks/upgrade_tools_live_safety_mock.py ~L182); sweep found no other fresh-env builder in the file. Merged `bc0ae138e`.
3. **FIXED — finding 3 (census completeness):** census EXTENDED, claim not weakened. Broadened census on origin/latest (beyond bare mktemp: HOME= to temp/scratch dirs, `env -i HOME=`, `env HOME=`, Python env dicts, `monkeypatch.setenv("HOME")`, EMPTY_HOME/PARITY_HOME-style fakes, documented run-forms) found **45 additional fake-HOME files**; all pinned by three new modules (fhr-f1/f2/f3). Final population: **147 harness files**. The "every establishment point" claim now matches the final census, with the exclusions above documented.
4. **FIXED — finding 4 (handoff accuracy):** the TRUE_HOME-derived misstatement removed; every claim in this handoff matches the code (counts, forms, sites).

## What is UNTESTED

- No edited harness was executed end-to-end (scope: edit + syntax-check only). `bash -n` / `py_compile` rc=0 on all 147 files; 11 evidence-template files fail raw `bash -n` identically at base (pre-existing `<placeholder>` templates — not introduced).
- The measurement proves the pin mechanism on the real Go workload (`llm-supervisor-proxy`), not on any edited harness itself.
- PIP/UV pin legs unmeasured (the measurement workload has no pip/uv phase).

## Known risks

- Pins are absolute `/home/nea` paths — host-specific; on another host Go recreates the dirs on demand (safe, but the sharing benefit is host-specific).
- **Production executor env allowlist** (daemon `executor_env` for systemd-run upgrade services) does NOT propagate GOMODCACHE/GOCACHE — production code, outside this harness-only scope; flagged as a follow-up (relevant only if an upgrade service ever runs Go).
- `tests/unit/test_makefile_install_guard.py` sudo-arm pins ride `sudo env VAR=...` argv semantics (the test's own documented mechanism).
- m6: `tests/mocks/upgrade_tools_live_safety_mock.py` `_SAVED_ENV_KEYS` was not extended to the two cache vars — pins persist in `os.environ` after the run (harmless; coder-noted).
- Measurement residue: ~82 KB of Go telemetry counters + an empty sumdb dir per pinned run (`GOTELEMETRY=off` would remove it; not pinned, to keep the build env faithful).
- Integration seams: 13 disjoint branches merged `--no-ff`, zero conflicts; cross-module interaction is limited to consumers of the two shared helpers inheriting exported pins — intended and verified.
- Environment anomaly: two coder worktrees vanished mid-turn (anomaly 253dea0e, reported by the coders); both recreated from their branches with zero work lost — no impact on the final tree. One brief listed 4 pack paths under `test/packs/` that actually live in `tests/packs/` — the coder edited the real files.

## How to verify

- `git diff --name-only 674c0bdd..HEAD -- ':!.agents/shared/planning/sonic-team/fake-home-reclaim' | wc -l` → **147**
- `bash -n` every changed `.sh`; `python3 -m py_compile` every changed `.py` → rc 0 (except the 11 pre-existing placeholder templates, failing identically at base)
- `git grep -l GOMODCACHE -- '*.sh' '*.py' | wc -l` → **149** (147 + the 2 measurement scripts)
- Reachability: every `env -i` window carrying a HOME contains GOMODCACHE; no `-u GOMODCACHE`/`-u GOCACHE` anywhere in the population
- Measurement: `part2-measurement.md` (+ raw `part2-measurement.log`): BEFORE **965,274,468 B** vs AFTER **82,110 B** in the fake HOME; shared module-cache entries **17 → 17**; `GOPROXY=off` build rc=0.

## Bash-raises used

- none — no bash command exceeded 600 s; the two measurement runs went through `proc` (1800 s auto-kill), which is not a bash raise.

## Complexity self-assessment

- **medium** — broad (147-file) but uniform additive 2–4 line env pins; zero logic change; disjoint partitions; no handover override. (The front-door priority change altered the release choreography only, not the complexity band.)

## Part 2 measurement (PROOF — a measurement, not a test that passes)

Real Go build = `llm-supervisor-proxy` (go.mod is the exact leaked fingerprint: tiktoken-go, jsonrepair, regexp2, modernc.org/sqlite, golang.org/x/*, jackc/pg*), `go build ./...`, both legs at `GOTOOLCHAIN=go1.26.0` (the leaked builds' toolchain; the bare `go 1.26` line makes `auto` select the unpublished name "go1.26" — attempt-1 evidence preserved).

| leg | fake-HOME bytes | go env inside env | wall | network |
|---|---|---|---|---|
| BEFORE (no pins) | 0 → **965,274,468 B** (+920.5 MiB: 754.5 MB `go/pkg/mod` incl. toolchain + 210.6 MB `.cache/go-build`) | `$HOME/go/pkg/mod`, `$HOME/.cache/go-build` | 52.94 s | 19 modules + toolchain downloaded |
| AFTER (pins) | 0 → **82,110 B** (+80.2 KiB telemetry residue; `go/pkg/mod` and `.cache/go-build` ABSENT) | `/home/nea/go/pkg/mod`, `/home/nea/.cache/go-build` | 8.04 s | none |
| AFTER + `GOPROXY=off` | delta unchanged (82,110 B) | shared paths | 3.35 s | impossible — rc=0 |

- Guard: `ls /home/nea/go/pkg/mod | wc -l` = **17 before → 17 after** (unchanged); shared build cache absorbed the artifacts (+19.9 MiB), which is its job.
- Verdict: the pin removes **965,192,358 B (99.99%)** of per-run fake-HOME footprint on this workload. Scratch fake HOMEs and the copied source were removed afterward — no new fake HOMEs left.

## POK/KB block (verbatim rule text — the leader writes the KB record at completion; POK is scope-refused on this project, do NOT duplicate the write)

"A HERMETIC FAKE HOME MUST NOT CAPTURE THE TOOLCHAIN CACHES — pin GOMODCACHE and GOCACHE (and PIP_CACHE_DIR/UV_CACHE_DIR where relevant) to shared, content-addressed paths; a fresh $HOME silently buys a fresh module cache, costing disk, network and compile time on every run."
