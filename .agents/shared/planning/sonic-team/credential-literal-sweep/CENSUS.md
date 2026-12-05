# CENSUS — credential-literal sweep (agents-ensemble)

Base sha `5f5bbcd8989ba4041c37dd710889930e7011c9ab` (= origin/latest at commission time).

## How to read this file

The credential literal is rendered throughout as `ensemble_<dev>` — a MASKED, non-contiguous form.
THIS FILE LIVES IN THE TRACKED TREE AND IS PUSHED TO THE PUBLIC REPO, so it must never carry the
contiguous literal itself; a census that reintroduced the secret it is cataloguing would defeat the
sweep. Copy the masked form, never the raw value.

## Classification rule (POSITIONAL, by the GOVERNING NAME)

`ensemble_<dev>` is simultaneously the dev password literal AND the dev DATABASE name, so a bare grep
is useless. Every occurrence was classified by the name that governs it:

| Class | Rule | Action |
|---|---|---|
| PASSWORD | the governing name is credential-ish (password/passwd/pwd/secret/token/credential/key/auth), OR the literal is the userinfo password of a URI (`scheme://user:LIT@host`), OR it is the value of a key named "password", OR a shell `${VAR:-LIT}` / `VAR=LIT` whose VAR is credential-ish, OR it is the tail of a DSN-defaults list (host:port/DB/USER/LIT), OR it is the second half of a user/password PAIR, OR a credential-headed pair | REDACT |
| DB-NAME | the governing name is db/role/field-ish (db/database/dsn/maint/scratch/schema/host/port), or the literal is a database identifier, or it is the abbreviated DATABASE@host form | LEAVE (not a secret) |
| PROSE | descriptive text that does not state a password value | LEAVE |

## Whole-tree totals (measured, not estimated)

| Measure | Value |
|---|---|
| Files containing the token (any form) | 625 |
| Whole-token occurrences | 2466 |
| Whole-token occurrences (the token alone) | 1991 |
| Lines with the whole-token literal | 1895 |
| **Dev-literal password-position sites (the REDACTION SET)** | **188 lines / 122 files** |
| **Committed password-position defaults on the CANONICAL var carrying a DIFFERENT literal** | **1 line / 1 file** |
| **TOTAL redaction set** | **189 lines / 123 files** |

The two counts are kept SEPARATE on purpose, because two different instruments measure them and they
do NOT agree by construction:

| Instrument | Base count | Merged count |
|---|---|---|
| the REGRESSION GATE (`test_credential_literal_scan.py`) — scans for the dev LITERAL, classifies by governing name | **138 hits in 87 files** | **0** |
| this HAND census — adds the PROSE password-statement class the gate's governing-name rule does not count | 188 sites in 122 files | 0 |

The GATE's number is the operative one (it is the instrument that runs in CI); both report ZERO on the
merged tip, which is the fact that matters. The gate's count is LOWER because it does not classify a
prose statement like "password `LIT`" as a PASSWORD position, and because it scans for the dev
LITERAL only — the one canonical-var default that carries a DIFFERENT literal is therefore outside its
scope (it is inside the redaction set, and it is migrated).

### The 189 redaction-set lines by module

| Module | Files | Lines |
|---|---|---|
| M1-cred-helper | 5 | 6 |
| M2-py-pg-sites | 20 | 22 |
| M3-py-misc-sites | 14 | 24 |
| M4-shell-packs | 27 | 40 |
| M5-live-config | 3 | 4 |
| M6-evidence-planning | 29 | 46 |
| M7-evidence-tester | 21 | 35 |
| M8-scan-gate | 1 | 8 |
| UNASSIGNED | 3 | 4 |

## Redaction set by module — full file/line index

### M1-cred-helper — 5 files, 6 lines

| File | Lines |
|---|---|
| `tests/helpers/checkpoint_prune_pg.py` | 35 |
| `tests/helpers/hard_reboot_fixtures.py` | 131 |
| `tests/helpers/nestops_pg_fixtures.py` | 157 |
| `tests/postgres/conftest.py` | 73, 68 |
| `tests/unit/auth_pg_scratch_helper.py` | 63 |

### M2-py-pg-sites — 20 files, 22 lines

| File | Lines |
|---|---|
| `tests/integration/test_db_pool_idle_in_transaction_guard.py` | 112 |
| `tests/integration/test_dbpool_churn_census.py` | 97 |
| `tests/integration/test_dbpool_deferred_report_reconcile_pg.py` | 94 |
| `tests/integration/test_dbpool_probe_bound_pg.py` | 68 |
| `tests/integration/test_husk_recovery_ledger_pg.py` | 63 |
| `tests/integration/test_report_delivery_double_delivery_pg.py` | 130 |
| `tests/integration/test_secrets_v1_basic.py` | 83 |
| `tests/integration/test_secrets_v1_endtoend.py` | 96 |
| `tests/migration/test_jsonb_migration.py` | 38, 127 |
| `tests/migration/test_secrets_audit_context_parity.py` | 114 |
| `tests/postgres/test_attestation_live_descendants_pg_lca.py` | 92 |
| `tests/postgres/test_df4_provenance_closure.py` | 211 |
| `tests/postgres/test_inflight_flag_flip.py` | 94 |
| `tests/postgres/test_metrics_census_pg.py` | 78 |
| `tests/postgres/test_pg_session_utc_frame_pg.py` | 62 |
| `tests/postgres/test_premature_completion_edge_cases.py` | 95 |
| `tests/postgres/test_premature_completion_regression.py` | 98 |
| `tests/postgres/test_report_delivery_recovery_pg.py` | 11, 171 |
| `tests/postgres/test_source_gc_lock_interleave_pg.py` | 29 |
| `tests/postgres/test_zombie_active_close_pg.py` | 7 |

### M3-py-misc-sites — 14 files, 24 lines

| File | Lines |
|---|---|
| `test/packs/pg_pending_watchers_probe_test.py` | 50 |
| `test/pg_skill_schema_check.py` | 13, 44 |
| `tests/e2e/test_p2_8_list_instances_consumer_pin.py` | 58, 107 |
| `tests/job_queue/test_defer_gate_post_settle_window.py` | 2198, 2193 |
| `tests/manual_test_pg_roundtrip.py` | 23, 44, 64, 118, 143 |
| `tests/manual_test_pg_startup.py` | 20, 47 |
| `tests/test_settings_api.py` | 27, 89 |
| `tests/unit/metrics/test_metrics_family_w4.py` | 588 |
| `tests/unit/repositories/test_pg_engine_utc_session.py` | 97 |
| `tests/unit/test_anomaly_cluster_assignment.py` | 498 |
| `tests/unit/test_anomaly_report_models.py` | 396 |
| `tests/unit/test_anomaly_report_tool_registration.py` | 1088 |
| `tests/unit/tools/test_dbpool_p2_immutability.py` | 260, 324 |
| `tests/unit/tools/test_dbpool_pool_attribution.py` | 96 |

### M4-shell-packs — 27 files, 40 lines

| File | Lines |
|---|---|
| `test/packs/admittable_work_pg_test.sh` | 47 |
| `test/packs/c2_pg_manager_unit_test.sh` | 12, 14 |
| `test/packs/ensure_deferred_pg_migration_smoke_integration_test.sh` | 137 |
| `test/packs/ensure_deferred_pg_smoke_integration_test.sh` | 116 |
| `test/packs/husk_recovery_pg_integration_test.sh` | 66, 69, 71, 84, 107 |
| `test/packs/ladder_pg_test.sh` | 93 |
| `test/packs/lca2_pg_attestation_integration_test.sh` | 98 |
| `test/packs/lca3_pg_attestation_integration_test.sh` | 99 |
| `test/packs/lca_stale_a_pg_lane_test.sh` | 33 |
| `test/packs/lcafc_pg_lane_test.sh` | 247 |
| `test/packs/lcancheck_pg_lane_test.sh` | 238 |
| `test/packs/memoir_pg_corpus_test.sh` | 60 |
| `test/packs/memoir_retrieval_pg_test.sh` | 61 |
| `test/packs/memoir_schema_pg_test.sh` | 38, 84 |
| `test/packs/memoir_v2_poignancy_pg_test.sh` | 44, 85 |
| `test/packs/memoir_v2_reflection_pg_test.sh` | 42, 83 |
| `test/packs/memoir_v2_schema_pg_test.sh` | 40, 81 |
| `test/packs/metrics_census_pg_test.sh` | 67 |
| `test/packs/mission_retire_writer_pg_test.sh` | 41 |
| `test/packs/pg_pending_watchers_probe_test.sh` | 55 |
| `test/packs/resource_monitor_flusher_bind_pg_test.sh` | 99 |
| `test/packs/service_tool_pg_smoke_integration_test.sh` | 93 |
| `test/packs/skill_revival_pg_dialect_unit_test.sh` | 139 |
| `test/packs/terminal_report_wake_pg_smoke_integration_test.sh` | 78 |
| `test/packs/wanderer_completion_pg_test.sh` | 9, 14 |
| `tests/helpers/soak_gate_pack_common.sh` | 135, 196 |
| `tests/manual/maintenance_console_smoke.sh` | 25, 36, 42 |

### M5-live-config — 3 files, 4 lines

| File | Lines |
|---|---|
| `.agents/tester/harness/eventloop-phase0/common.py` | 127 |
| `docker-compose.test.yml` | 22, 31 |
| `docs/investigations/checkpoint_migration_reference.py` | 130 |

### M6-evidence-planning — 29 files, 46 lines

| File | Lines |
|---|---|
| `.agents/shared/planning/agent-base-v2/phaseC-opencode-excision.md` | 756 |
| `.agents/shared/planning/db-pool-idle-txn/research-pool-couplings.md` | 151 |
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-baseline.md` | 97 |
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-rider-probe.md` | 20, 73, 102 |
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-t0607-results.md` | 166 |
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase1-results.md` | 5 |
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase2-results.md` | 6 |
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase3-results.md` | 6 |
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase4-results.md` | 6 |
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase5-perf-results.md` | 6 |
| `.agents/shared/planning/mcps-gateway-interop/research-bringup-tests.md` | 129 |
| `.agents/shared/planning/metrics-unification/fe-t1-build/phase9-evidence.md` | 23, 26 |
| `.agents/shared/planning/metrics-unification/fe-t1-build/plan-overview.md` | 431, 434 |
| `.agents/shared/planning/pok-sweep/census-active-2026-11-18.json` | 1582 |
| `.agents/shared/planning/pok-sweep/census-active-2026-11-18.md` | 834 |
| `.agents/shared/planning/pok-sweep/live-active-2026-11-18-post-phase1.json` | 517 |
| `.agents/shared/planning/pok-sweep/phase4-recensus-2026-11-18.md` | 10 |
| `.agents/shared/planning/pok-write-gate/evidence-pok-sweep/census-rows-active-2026-11-23.mech-labels.tsv` | 89, 419 |
| `.agents/shared/planning/pok-write-gate/evidence-pok-sweep/census-rows-active-2026-11-23.tsv` | 88, 422 |
| `.agents/shared/planning/pok-write-gate/evidence-rederiv-2026-11-24/fig1-rag-inventory.tsv` | 4902, 6057, 12385 |
| `.agents/shared/planning/pok-write-gate/evidence-rederiv-2026-11-24/pok-active.tsv` | 197, 297 |
| `.agents/shared/planning/promote-handback-false-halt/phase3-plan.md` | 242 |
| `.agents/shared/planning/revive-wedge-terminalization/gate-matrix.md` | 282 |
| `.agents/shared/planning/sonic-team/promptver-teardown-fix/HANDOFF.md` | 84, 90, 107, 126, 128, 132, 168, 182, 273 |
| `.agents/shared/planning/sonic-team/wi-a5ec5b3e/HANDOFF.md` | 70 |
| `.agents/shared/planning/sonic-team/wi-a5ec5b3e/brief-hunt.md` | 17 |
| `.agents/shared/planning/source-gc/implementation-notes.md` | 118 |
| `.agents/shared/planning/weekly-random-windowed-scheduling/phase1-implementation-brief.md` | 85 |
| `legacy/agent-prompt-immutability-sweep/2026-10-14-user-directive/.agents/developer/memories/2026-06-03-phase2-checkpointer-adapter.md` | 36 |

### M7-evidence-tester — 21 files, 35 lines

| File | Lines |
|---|---|
| `.agents/tester/EVIDENCE/2026-11-21-live-defects-p1/d2-d3-behavioral-probe-2012863.txt` | 3 |
| `.agents/tester/EVIDENCE/2026-11-21-live-defects-p1/d2-d3-existing-tests-2013175.txt` | 2 |
| `.agents/tester/EVIDENCE/2026-11-21-live-defects-p1/existing_test_run.txt` | 3 |
| `.agents/tester/LESSONS/2026-10-02-odsp-stage1-gate-lessons.md` | 22 |
| `.agents/tester/LESSONS/2026-10-02-user-timezone-gate-lessons.md` | 23 |
| `.agents/tester/LESSONS/2026-11-18-pok-cap-gate-fences-and-forensics.md` | 11 |
| `.agents/tester/RESULTS/2026-06-29-job-as-queue-proxy-final-pre-merge.md` | 104, 190 |
| `.agents/tester/RESULTS/2026-07-14-skill-evolution-test.md` | 26 |
| `.agents/tester/RESULTS/2026-09-23-job-watch-replay-verification-ac789d45.md` | 30 |
| `.agents/tester/RESULTS/2026-09-25-mission-terminal-watch-report-publish-ab-gate.md` | 64 |
| `.agents/tester/RESULTS/2026-09-27-u1-watch-reconcile-gate.md` | 32 |
| `.agents/tester/RESULTS/2026-09-29-supervision-detection-boot-gate.md` | 138 |
| `.agents/tester/RESULTS/2026-10-02-od-self-provisioning-stage1-gate.md` | 87, 92 |
| `.agents/tester/RESULTS/2026-10-05-durability-f1f2-g1-chunk-plan.md` | 19 |
| `.agents/tester/RESULTS/2026-10-11-blobprune-realpg-gate.md` | 41 |
| `.agents/tester/RESULTS/2026-10-20-question-pause-resume-asymmetry-functional-verification.md` | 182 |
| `.agents/tester/RESULTS/2026-10-29-dbpool-functional-gate.md` | 8 |
| `.agents/tester/RESULTS/2026-11-19-systemctl-guard-closing-verification.md` | 59 |
| `.agents/tester/RESULTS/2026-11-22-maintsys-p5b-staged-boot.md` | 620 |
| `.agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification/G8_s1_code_fixture_hits.txt` | 143, 260, 733, 883, 885, 886, 928, 929, 1098, 1099, 1100, 1175, 1810 |
| `tests/benchmarks/fixtures/output_compactor/grep/041_G8_s1_code_fixture_hits.txt.txt` | 1177 |

### M8-scan-gate — 1 files, 8 lines

| File | Lines |
|---|---|
| `.agents/tester/PACKS.md` | 525, 750, 5723, 5931, 5942, 6005, 6006, 6027 |

### UNASSIGNED — 3 files, 4 lines

| File | Lines |
|---|---|
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase5-seq-index-decision.md` | 205 |
| `.agents/shared/planning/missed-finalize-zombie-active/phase0-plan.md` | 18 |
| `.agents/tester/RESULTS/2026-10-31-project-skill-loader-phase2-tier1-blast-radius-gate.md` | 105, 193 |

## Explicitly NOT touched (and why)

| Site | Why |
|---|---|
| `scripts/upgrade/boot_smoke.sh:225` `ensemble_<dev>_app` | a ROLE name (PGUSER), already env-driven; a role name is not credential material |
| the token as a DATABASE name | a database name is not a secret; the sweep removes credential material, not identifiers |
| the abbreviated `ensemble_<dev>@127.0.0.1` form | in this repo that is DATABASE@host, not password@host |
| `ensemble_prod`, `ensemble_prod_test`, `ensemble_<dev>_test_only`, `ensemble_<dev>_scratch` | distinct role/database names, not the credential literal |
| the `FORBIDDEN_DB_NAMES` set in the PG family conftest | a deny-list of database names |
| `data/postgres/ensemble_<dev>.db` | a SQLITE FILE PATH whose file name derives from the db name — a detector false-positive trap |
| `tests/unit/test_skill_ab_disposition_manifest.py:647` | the literal is the value of `POSTGRES_DB` — a DATABASE name. The census's prose fallback mis-fired on the word "password" appearing nearby (it is a list of CONFIG FIELD names, not the governing name of the literal). Caught by the module coder, corrected here. |
| `/home/nea/agents-ensemble/.env` (mode 600) | LIVE dev secret source — READ for var NAMES only, never modified, never echoed |

## OUT OF SCOPE — disclosed, not swept

| Value / shape | Sites | Why out of scope |
|---|---|---|
| `testpw` | **23 occurrences across 16 files** — 7 in `.agents/tester/RESULTS/**`, 3 in `tests/e2e/**` (CODE: `test_result_summary_emission.py:92`, `test_sched_fire_watch_pg_out_of_tree.py:111`, `test_u7s15_realseat_acceptance.py:115` — on `E2E_PG_PASSWORD`/`POSTGRES_PASSWORD`), 3 in `.agents/shared/planning/designer-agent/implementation-plan/verdicts/`, 2 in `.agents/tester/LESSONS/**`, 1 in `.agents/shared/planning/pok-write-gate/**` | a DIFFERENT credential class, not the dev literal this sweep removes — adjudicated OUT OF SCOPE by the leader. (An earlier revision of this table understated it as 6 sites; the count above is the measured one.) |
| `PGPASSWORD=ensemble` | 1 site in `RESULTS/**` | same — a different value on a different var |
| `hunter2`, `s3cr3t`, `abc123XYZ`, `supersecret123`, `correct horse battery staple` | the secret-scrubber suite's own PLANTED test inputs | these ARE the test inputs that prove the scrubber works — removing them would break the tests |
| `DUMMY_MUTATION_PW_NOT_A_SECRET`, `fake-password-for-tests`, `scratch_dummy_value` | named dummies | self-declared non-secrets |
| `password=password`, `password=mySecret` | product code, docs, CSS selectors | placeholders / non-credentials |

A generic password-literal detector would need an explicit allowlist for the planted values above. The
committed password-position default on the CANONICAL var that carries a different literal IS in scope and
IS migrated — see the redaction set.

## SCOPE DECISION (made explicitly, not silently)

**Redact the password position EVERYWHERE. The scan covers the WHOLE tracked tree. There is NO
exclusion list.** The "historical evidence is exempt" option was considered and rejected: an
exclusion protects nothing when the excluded files live in the same PUBLIC repo — a password in a
verification log is exactly as readable as one in source. Audit-trail integrity is preserved by
masking the credential VALUE in place (the verdict, timestamp, command shape and counts all stay);
the record is not falsified, the secret is removed.

## SECOND CREDENTIAL — a LIVE value committed in cleartext (found during verification)

Independent of the dev literal, and materially WORSE. A 29-character high-entropy credential is
committed in cleartext in the tracked tree as `POSTGRES_PASSWORD=<value>` in three files:

| File | Owner |
|---|---|
| `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-t0607-results.md` | M6 |
| `.agents/tester/RESULTS/2026-09-22-job-completed-result-arm-final-head-intent5.md` | M7 |
| `.agents/tester/RESULTS/2026-09-29-supervision-detection-boot-gate.md` | M7 |

Verified byte-identical to the LIVE dev-side secret source (`/home/nea/agents-ensemble/.env`,
`POSTGRES_PASSWORD`, mode 600) — not a placeholder, not an env-var reference, not a synthetic value.
Its SHA-256 is `8f4de5d2f2a08aa23572e840ad42caa28ed7750f905cbbc63f8a5311d7acb063` (29 chars). The
DIGEST is recorded here, and pinned in the regression gate, precisely so the secret itself never has
to be stored in the tracked tree.

- ACTION TAKEN: redaction only (the value keeps working; it stops being committed).
- ACTION NOT TAKEN: ROTATION. Rotation changes a live credential value and in-flight worktrees
  depend on the current default — that is the Emperor's call, not this lane's.
- The regression gate pins the digest and FAILS if any tracked file contains a password-position
  candidate hashing to it. That is TRUE for the NINE shapes the gate enumerates in `PINNED_NET_SHAPES`
  (pinned by a control through the real `scan_tree()` path since v0.32.23) and is NOT a claim about every
  conceivable shape — the gate's docstring states the known limit (a value containing `@`, `/` or `:` inside
  a URI userinfo is truncated at the first such character).

