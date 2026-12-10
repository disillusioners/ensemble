HANDOFF_PATH = .agents/shared/planning/sonic-team/fake-home-reclaim/HANDOFF.md

# HANDOFF — fake-home-reclaim (Emperor's direct order 2026-12-10T03:1xZ)

Commission: **Part 1** — reclaim exactly nine orphaned fake HOMEs (executed FIRST and ALONE; receipt `part1-receipt.md`, commit `984914ba6`, df −4,841,320,448 B, 9/9 REMOVED, 0 exclusions). **Part 2** — root-cause fix: pin the toolchain caches in every harness that sets a fake HOME. Release choreography per front-door directive: commit on the integration branch ONLY — no push / tag / stage (Ari merges to origin/latest, cuts the release, promotes).

## Files touched across modules

Part 2 — **102 files** (48 .sh, 54 .py), +257/−22; every deletion is a line-rewrite that appends pins to an existing command/docstring line (token-level audit; see Known risks for the one revision bounce).

**fhr-m1 — evidence harnesses (9)**
.agents/shared/planning/rogue-containment/harness/boot_rogue_mirror.sh · .agents/tester/EVIDENCE/2026-10-19-job-scoped-answer-gate/p9/run-smoke.sh · .agents/tester/EVIDENCE/plane-pm-smoke-2026-11-02/setup_leg.sh · .agents/tester/EVIDENCE/plane-pm-smoke-2026-11-02/boot_leg.sh · .agents/tester/EVIDENCE/plane-pm-tier2-2026-11-02/run_shard.sh · .agents/tester/RESULTS/assets/2026-11-09-views-session-bypass/cells/lib.sh · .agents/tester/RESULTS/assets/2026-11-09-views-session-bypass/rekill2/rk_lib.sh · .agents/tester/RESULTS/assets/2026-11-09-views-session-bypass/reprobe/rp_lib.sh · .agents/tester/RESULTS/assets/2026-11-11-skill-capture-admission-proof/scripts/boot_v2.sh

**fhr-m2 — raw drivers + planning scratch (8)**
.agents/tester/RESULTS/raw/2026-10-29-dbpool-gate-key-evidence/fm/f4a/fm4a_driver.py · .agents/tester/RESULTS/raw/2026-10-29-dbpool-gate-key-evidence/fm/wholetree/driver-fmwt.sh · .agents/tester/RESULTS/raw/2026-10-29-dbpool-gate-key-evidence/mut2/leg1_fence_copy.sh · .agents/tester/RESULTS/raw/2026-10-29-dbpool-gate-key-evidence/mut2/leg1_ladder_baseline_copy.sh · .agents/tester/RESULTS/raw/2026-10-29-dbpool-wholetree-head/driver2.sh · .agents/tester/RESULTS/raw/2026-10-29-dbpool-wholetree-head/aggregate.py · .agents/shared/planning/central-metrics-v1/evidence/p3-scratch/adjudicate_diff_ids.py · .agents/shared/planning/central-metrics-v1/evidence/p3-scratch/prove_grouping_signature.py

**fhr-m3 — helpers + boot_smoke + tests/packs (12)**
scripts/upgrade/boot_smoke.sh · tests/upgrade_test_lib.sh · tests/helpers/preflight_pack_common.sh · tests/helpers/soak_gate_pack_common.sh · tests/packs/dbpool_collected_fence.sh · tests/packs/dbpool_gate_ladder.sh · tests/packs/promote_handback_halt_gate_legs_test.sh · tests/packs/release_retention_eviction_pack.sh · tests/packs/sched_fire_watch_acceptance.sh · tests/packs/sched_fire_watch_pg_acceptance.sh · tests/packs/promote_soak_grace_burst_test.sh · tests/packs/soak_gate_mcp_warmup_acceptance.sh

**fhr-m4 — test/packs (14)**
test/packs/ari_managing_empyrea_unit_test.sh · hard_reboot_drill_e2e_test.sh · image_gen_lane_a.sh · memoir_boot_smoke_test.sh · memoir_w8_boot_abort_test.sh · mission_retire_writer_pg_test.sh · skill_id_verbatim_contract_unit_test.sh · skill_keeper_confinement_behavioral_unit_test.sh · skill_keeper_read_scope_unit_test.sh · skill_sink_class_containment_unit_test.sh · skill_tools_display_hygiene_unit_test.sh · skill_tools_surface_unit_test.sh · sonic_instances_list_anchor_family_unit_test.sh · sonic_instances_list_anchor_param_unit_test.sh

**fhr-m5 — tests/*.sh + drills (9)**
tests/test_agent_restart_sim.sh · tests/test_dev_sh_exit_trap_scope.sh · tests/test_journal_splice.sh · tests/test_release_journal.sh · tests/test_promote_plugin_staleness.sh · tests/test_guidelines_payload.sh · tests/test_launcher.sh · tests/test_install_root_layer1.sh · test/drills/post_restart_arm_notify_drill.sh

**fhr-m6 — py integration/postgres/support/mocks (12)**
tests/support/mcp_warmup_probe.py · tests/integration/test_checkpoint_pool_burst_shapes.py · test_checkpoint_pool_ghost_waiters.py · test_db_pool_idle_in_transaction_guard.py · test_dbpool_churn_census.py · test_dbpool_deferred_report_reconcile_pg.py · test_dbpool_probe_bound_pg.py · test_mcp_degrade_alone.py · tests/postgres/test_dbpool_mission_mint_pg.py · test_dbpool_probe_starvation_pg.py · test_dbpool_wedge_capture_pg.py · tests/mocks/upgrade_tools_live_safety_mock.py

**fhr-m7 — py dbpool unit + splice helper (18)**
tests/unit/tools/test_dbpool_{audit_record,census_families,consistency_pin,fix_site_static,guard_pack_selfcheck,honesty_blocks,mission_mint,occupancy_static,p2_immutability,pool_attribution,probe_bound,probe_failure_class,probe_retention_static,repair_engine_isolation,residence_static,txn_hygiene,wedge_capture_static}.py · tests/unit/tools/test_upgrade_splice_helper.py

**fhr-m8 — py unit rest (20)**
tests/unit/agents/test_aegis_security_family.py · tests/test_charter_mermaid_probe_posix.py · tests/test_charter_render_capture.py · tests/test_custom_agent_lifecycle.py · tests/test_resource_{charge_seams,control_seam,deep_scan,monitor_api,monitor_sampler,monitor_self_cost,monitor_storage,pid_registry}.py · tests/unit/routers/test_resources_{anomalies,traceback}.py · tests/unit/services/test_resource_{anomaly,traceback}.py · tests/unit/test_disk_sweep_fence.py · tests/unit/test_makefile_install_guard.py · tests/unit/test_run_disk_inflight_detector_wrapper.py · tests/unit/test_stop_ensemble_default_guard.py

**Planning artifacts on this branch:** part1-manifest.md, part1-CMDS.log (gitignored), part1-REFUSALS.log (gitignored), part1-receipt.md, part1-lsof-snapshot.txt, part1-worktree-registry-snapshot.txt, briefs/fhr-m*.md, part2-measure.sh, part2-measure-v2.sh, part2-measurement.md, part2-measurement.log (gitignored).

## What changed

- Every fake-HOME establishment point in the harness population now pins **GOMODCACHE=/home/nea/go/pkg/mod** and **GOCACHE=/home/nea/.cache/go-build** immediately after the fake HOME is set — form per file: shell export block / per-command env / sourced-helper export / Python env dict / os.environ session fixture / documented house run-form (module reports state the form per file; `tests/upgrade_test_lib.sh` uses the TRUE_HOME-derived form).
- **PIP_CACHE_DIR=/home/nea/.cache/pip** and **UV_CACHE_DIR=/home/nea/.cache/uv** added where the harness or its children run pip/uv (soak helper + its two consumers; makefile install guard).
- HOME stays the fake dir; no other env var, escape guard, fence, or cleanup logic changed. GOMODCACHE/GOCACHE appeared NOWHERE in the repo at base (674c0bdd).
- **Integration revision bounce:** the dropped-content audit caught m4 replacing `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` (instead of adding pins after it) in the two `sonic_instances_list_anchor_*` packs; the owning coder restored it (`44aef239`), re-merged clean.
- **Part 1 (landed first on this branch, before any Part 2 edit):** nine orphaned fake HOMEs removed; per-path verdicts, df before→after, and the df-delta vs per-path-sum explanation in `part1-receipt.md`.

## What is UNTESTED

- No edited harness was executed end-to-end (scope: edit + syntax-check only). `bash -n` / `py_compile` rc=0 on all 102 files; 11 evidence-template files fail raw `bash -n` identically at base (pre-existing `<placeholder>` templates — not introduced).
- The measurement proves the pin mechanism on the real Go workload (`llm-supervisor-proxy`), not on any edited harness itself.
- PIP/UV pin legs unmeasured (the measurement workload has no pip/uv phase).

## Known risks

- Pins are absolute `/home/nea` paths — host-specific; on another host Go recreates the dirs on demand (safe, but the sharing benefit is host-specific).
- `tests/unit/test_makefile_install_guard.py` sudo-arm pins ride `sudo env VAR=...` argv semantics (the test's own documented mechanism).
- m6: `tests/mocks/upgrade_tools_live_safety_mock.py` `_SAVED_ENV_KEYS` was not extended to the two cache vars — pins persist in `os.environ` after the run (harmless; coder-noted).
- Measurement residue: ~82 KB of Go telemetry counters + an empty sumdb dir per pinned run (`GOTELEMETRY=off` would remove it; not pinned, to keep the build env faithful).
- Integration seams: 8 disjoint branches merged `--no-ff`, zero conflicts; the only cross-module interaction is consumers of the two shared helpers (preflight/soak) inheriting exported pins — intended.
- The 4 benign audit artifacts (quote-position in two `fence_env` echo lines; dict close-brace move in the splice helper) were inspected directly — content preserved.

## How to verify

- `git diff --name-only 674c0bdd..HEAD -- ':!.agents/shared/planning/sonic-team/fake-home-reclaim' | wc -l` → **102**
- `bash -n` every changed `.sh`; `python3 -m py_compile` every changed `.py` → rc 0 (except the 11 pre-existing placeholder templates, failing identically at base)
- `git grep -l GOMODCACHE -- '*.sh' '*.py' | wc -l` → 104 (102 + the 2 measurement scripts)
- Measurement: `part2-measurement.md` (+ raw `part2-measurement.log`): BEFORE **965,274,468 B** vs AFTER **82,110 B** in the fake HOME; shared module-cache entries **17 → 17**; `GOPROXY=off` build rc=0.

## Bash-raises used

- none — no bash command exceeded 600 s; the two measurement runs went through `proc` (1800 s auto-kill), which is not a bash raise.

## Complexity self-assessment

- **medium** — broad (102-file) but uniform additive 2–4 line env pins; zero logic change; disjoint partitions; no handover override. (The front-door priority change altered the release choreography only, not the complexity band.)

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
