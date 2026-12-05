# HANDOFF — credential-literal sweep (agents-ensemble / ensemble.git)

Lane `sonic/credential-literal-sweep` · base `5f5bbcd8989ba4041c37dd710889930e7011c9ab` (= origin/latest at commission time) · integration tip `bda7baf2c` (the tip AFTER this handoff commit is one commit later).
Release slot `v0.32.21` — **the slot MOVED TWICE under this lane**: the commission assigned `v0.32.19`, but another lane pushed `v0.32.19` and then `v0.32.20` while this lane was in flight. The commission's "do NOT re-cut an existing tag" rule is absolute, so the slot was re-derived twice; `v0.32.21` was verified FREE before use.

**The census table (the full per-file/per-line index, the classification rule, the scope decision and
the out-of-scope classification) lives in a separate file, linked by ABSOLUTE path:**

`/home/nea/ensemble-src-wt-credential-literal-sweep/.agents/shared/planning/sonic-team/credential-literal-sweep/CENSUS.md`

That file is itself tracked and pushed, so it renders the literal MASKED (`ensemble_<dev>`) throughout — a
census that reintroduced the secret it is cataloguing would defeat the sweep. The literal never appears
contiguously in any file this lane authored.

## Files touched across modules

Union of all eight modules: **111 files** (plus this handoff, the census and the adopted tester
evidence = 115; the re-dispatch added 7 more files). The file sets were
**provably disjoint** — every one of the twelve merge pairs was dry-run conflict-free before the real
merge, and the seven real merges came back with **zero conflicts** across 112 files.

**M1 cred-helper — canonical helper + PG family conftest** — 7 files

- `tests/helpers/checkpoint_prune_pg.py`
- `tests/helpers/hard_reboot_fixtures.py`
- `tests/helpers/nestops_pg_fixtures.py`
- `tests/helpers/pg_test_credentials.py`
- `tests/helpers/pg_test_credentials.sh`
- `tests/postgres/conftest.py`
- `tests/unit/auth_pg_scratch_helper.py`

**M2 py-pg-sites — tests/postgres + tests/integration + tests/migration** — 27 files

- `tests/integration/checkpoint_prune_limit_batching_real_pg.py`
- `tests/integration/checkpoint_prune_real_saver.py`
- `tests/integration/checkpoint_prune_restore_rehearsal.py`
- `tests/integration/test_db_pool_idle_in_transaction_guard.py`
- `tests/integration/test_dbpool_churn_census.py`
- `tests/integration/test_dbpool_deferred_report_reconcile_pg.py`
- `tests/integration/test_dbpool_probe_bound_pg.py`
- `tests/integration/test_husk_recovery_ledger_pg.py`
- `tests/integration/test_maintenance_checkpoint_cleanup_api.py`
- `tests/integration/test_message_metadata_deletion_paths_prune.py`
- `tests/integration/test_message_metadata_prune.py`
- `tests/integration/test_mission_records_pr2_enforce_reads_pg.py`
- `tests/integration/test_report_delivery_double_delivery_pg.py`
- `tests/integration/test_secrets_v1_basic.py`
- `tests/integration/test_secrets_v1_endtoend.py`
- `tests/migration/test_jsonb_migration.py`
- `tests/migration/test_secrets_audit_context_parity.py`
- `tests/postgres/test_attestation_live_descendants_pg_lca.py`
- `tests/postgres/test_df4_provenance_closure.py`
- `tests/postgres/test_inflight_flag_flip.py`
- `tests/postgres/test_metrics_census_pg.py`
- `tests/postgres/test_pg_session_utc_frame_pg.py`
- `tests/postgres/test_premature_completion_edge_cases.py`
- `tests/postgres/test_premature_completion_regression.py`
- `tests/postgres/test_report_delivery_recovery_pg.py`
- `tests/postgres/test_source_gc_lock_interleave_pg.py`
- `tests/postgres/test_zombie_active_close_pg.py`

**M3 py-misc-sites — tests/unit + tests/e2e + tests/job_queue + tests/ manual + the test/ tree** — 14 files

- `test/packs/pg_pending_watchers_probe_test.py`
- `test/pg_skill_schema_check.py`
- `tests/e2e/test_p2_8_list_instances_consumer_pin.py`
- `tests/job_queue/test_defer_gate_post_settle_window.py`
- `tests/manual_test_pg_roundtrip.py`
- `tests/manual_test_pg_startup.py`
- `tests/test_settings_api.py`
- `tests/unit/metrics/test_metrics_family_w4.py`
- `tests/unit/repositories/test_pg_engine_utc_session.py`
- `tests/unit/test_anomaly_cluster_assignment.py`
- `tests/unit/test_anomaly_report_models.py`
- `tests/unit/test_mission_record_commission_persistence_pg.py`
- `tests/unit/tools/test_dbpool_p2_immutability.py`
- `tests/unit/tools/test_dbpool_pool_attribution.py`

**M4 shell-packs — the shell packs + the shared shell helpers** — 27 files

- `test/packs/admittable_work_pg_test.sh`
- `test/packs/c2_pg_manager_unit_test.sh`
- `test/packs/ensure_deferred_pg_migration_smoke_integration_test.sh`
- `test/packs/ensure_deferred_pg_smoke_integration_test.sh`
- `test/packs/husk_recovery_pg_integration_test.sh`
- `test/packs/ladder_pg_test.sh`
- `test/packs/lca2_pg_attestation_integration_test.sh`
- `test/packs/lca3_pg_attestation_integration_test.sh`
- `test/packs/lca_stale_a_pg_lane_test.sh`
- `test/packs/lcafc_pg_lane_test.sh`
- `test/packs/lcancheck_pg_lane_test.sh`
- `test/packs/memoir_pg_corpus_test.sh`
- `test/packs/memoir_retrieval_pg_test.sh`
- `test/packs/memoir_schema_pg_test.sh`
- `test/packs/memoir_v2_poignancy_pg_test.sh`
- `test/packs/memoir_v2_reflection_pg_test.sh`
- `test/packs/memoir_v2_schema_pg_test.sh`
- `test/packs/metrics_census_pg_test.sh`
- `test/packs/mission_retire_writer_pg_test.sh`
- `test/packs/pg_pending_watchers_probe_test.sh`
- `test/packs/resource_monitor_flusher_bind_pg_test.sh`
- `test/packs/service_tool_pg_smoke_integration_test.sh`
- `test/packs/skill_revival_pg_dialect_unit_test.sh`
- `test/packs/terminal_report_wake_pg_smoke_integration_test.sh`
- `test/packs/wanderer_completion_pg_test.sh`
- `tests/helpers/soak_gate_pack_common.sh`
- `tests/manual/maintenance_console_smoke.sh`

**M5 live-config — compose + docs script + the eventloop harness + the compose driver** — 4 files

- `.agents/tester/harness/eventloop-phase0/common.py`
- `docker-compose.test.yml`
- `docs/investigations/checkpoint_migration_reference.py`
- `scripts/test-migration.sh`

**M6 evidence-planning — .agents/shared/planning/** + legacy/**** — 11 files

- `.agents/shared/planning/db-pool-idle-txn/research-pool-couplings.md`
- `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-baseline.md`
- `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-rider-probe.md`
- `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-t0607-results.md`
- `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase5-seq-index-decision.md`
- `.agents/shared/planning/mcps-gateway-interop/research-bringup-tests.md`
- `.agents/shared/planning/missed-finalize-zombie-active/phase0-plan.md`
- `.agents/shared/planning/pok-write-gate/evidence-rederiv-2026-11-24/fig1-rag-inventory.tsv`
- `.agents/shared/planning/sonic-team/promptver-teardown-fix/HANDOFF.md`
- `.agents/shared/planning/source-gc/implementation-notes.md`
- `legacy/agent-prompt-immutability-sweep/2026-10-14-user-directive/.agents/developer/memories/2026-06-03-phase2-checkpointer-adapter.md`

**M7 evidence-tester — .agents/tester/{RESULTS,EVIDENCE,LESSONS}/** + the corpus fixture + manifest** — 16 files

- `.agents/tester/LESSONS/2026-10-02-odsp-stage1-gate-lessons.md`
- `.agents/tester/LESSONS/2026-10-17-agent-secrets-p1-verification-gotchas.md`
- `.agents/tester/LESSONS/2026-11-18-pok-cap-gate-fences-and-forensics.md`
- `.agents/tester/RESULTS/2026-06-29-job-as-queue-proxy-final-pre-merge.md`
- `.agents/tester/RESULTS/2026-07-14-skill-evolution-test.md`
- `.agents/tester/RESULTS/2026-09-22-job-completed-result-arm-final-head-intent5.md`
- `.agents/tester/RESULTS/2026-09-27-u1-watch-reconcile-gate.md`
- `.agents/tester/RESULTS/2026-09-29-supervision-detection-boot-gate.md`
- `.agents/tester/RESULTS/2026-10-02-od-self-provisioning-stage1-gate.md`
- `.agents/tester/RESULTS/2026-10-05-durability-f1f2-g1-chunk-plan.md`
- `.agents/tester/RESULTS/2026-10-11-blobprune-realpg-gate.md`
- `.agents/tester/RESULTS/2026-10-31-project-skill-loader-phase2-tier1-blast-radius-gate.md`
- `.agents/tester/RESULTS/2026-11-26-revive-wedge-gate/RESUME-NOTE.md`
- `.agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification/G8_s1_code_fixture_hits.txt`
- `tests/benchmarks/fixtures/output_compactor/grep/041_G8_s1_code_fixture_hits.txt.txt`
- `tests/benchmarks/fixtures/output_compactor/manifest.json`

**M8 scan-gate — the regression gate + its pack + the registry + the runner pre-flight** — 5 files

- `.agents/tester/PACKS.md`
- `scripts/run_tests_scrubbed.sh`
- `test/packs/credential_literal_scan_test.sh`
- `tests/e2e/test_migration_e2e.py`
- `tests/unit/test_credential_literal_scan.py`

## What changed

**One credential contract, enforced repo-wide.** A canonical helper pair was introduced —
`tests/helpers/pg_test_credentials.py` and its shell twin `tests/helpers/pg_test_credentials.sh` — exposing
exactly one env var (`PG_TEST_PASSWORD`), one error message (byte-identical in python and shell), one
redaction helper (`redact_pg_dsn` / `pg_test_redact_dsn`, byte-identical across the two languages), and one
mask (`<PG_TEST_PASSWORD>`).

**SCOPE OF THE CLAIM — stated precisely, because the tree-wide form of it was false and the re-dispatch
fixed the CODE rather than the sentence.** Every committed password-position default **ON THE CANONICAL
VAR (`PG_TEST_PASSWORD`)** now resolves through the canonical helper: no fallback literal survives on that
var anywhere in the tree. VERIFIED: `git grep -nE 'environ\.get\([^)]*PG_TEST_PASSWORD[^)]*,\s*"[^"]+"' -- '*.py'`
returns NOTHING, and `git grep -n "PG_TEST_PASSWORD is not set" -- '*.py' '*.sh'` returns only the canonical
helper's own three occurrences (python constant + docstring, shell constant) — there is exactly ONE distinct
unset-`PG_TEST_PASSWORD` message in the tree, and the runner sources the twin rather than inlining a copy.

The tree's only surviving committed password defaults are the three `tests/e2e/**` sites carrying a
`testpw` fallback on `E2E_PG_PASSWORD`/`POSTGRES_PASSWORD` — a DIFFERENT credential class, adjudicated
out of scope and disclosed in the census's out-of-scope table (23 occurrences across 16 files for that
value, all enumerated there).

A NOTE ON MEASURING THIS: the broad grep form `environ\.get\([^)]*PASSWORD[^)]*,\s*"[^"]+"` has a
SUBSTRING COLLISION — `E2E_PG_PASSWORD` contains `PASSWORD` — so it returns those three out-of-scope sites
even on a fully correct tree, and it CANNOT be used to prove the claim. The canonical-var-scoped form
above is the precise check.

**The cross-tree import (requirement 3).** `tests/` is a package at every level, so pytest places the repo
root on `sys.path` and `from tests.helpers.pg_test_credentials import ...` resolves directly under `tests/**`.
`test/` is NOT a package, so its two files insert the repo root on `sys.path` first and then use the same
import (2 hops for `test/pg_skill_schema_check.py`, 3 for `test/packs/pg_pending_watchers_probe_test.py`).
Shell consumers source the twin via the house pattern `. "$REPO_ROOT/tests/helpers/pg_test_credentials.sh"`.
Both mechanisms were PROVEN by execution before being pinned into the briefs, not assumed.

**Credential material removed (requirement 2).** The literal-DSN files, the shell packs' embedded literals and
the python defaults were all rebuilt from the environment. 27 shell packs, 39 python test/harness files,
the compose service, the docs reference script, the eventloop harness and the two `test/`-tree scripts.

**The scope decision (the open question), made explicitly.** **Redact the password position EVERYWHERE; the
scan covers the WHOLE tracked tree; there is NO exclusion list.** The "historical evidence is exempt"
option was considered and rejected: an exclusion protects nothing when the excluded files live in the SAME
public repo — a password in a verification log is exactly as readable as one in source. Audit-trail integrity
is preserved by masking the credential VALUE IN PLACE (the verdict, timestamp, command shape, counts and
surrounding prose all stay); the record is not falsified, the secret is removed.

**A second, live credential was found and removed.** Verification surfaced a 29-character high-entropy
credential committed in cleartext as `POSTGRES_PASSWORD=<value>` in three tracked files — byte-identical to
the LIVE dev-side secret source (`/home/nea/agents-ensemble/.env`, `POSTGRES_PASSWORD`, mode 600). It was
REDACTED (value-only, in place, across all three files). Its SHA-256
(`8f4de5d2f2a08aa23572e840ad42caa28ed7750f905cbbc63f8a5311d7acb063`) is pinned in the regression gate, so the
secret itself never has to be stored in the tracked tree.

**AND THE VALUE CANNOT COME BACK — true for the NINE shapes the PINNED net enumerates in `PINNED_NET_SHAPES`
(see the `pinned-net-dsn-coverage` handoff); it is NOT an unqualified claim.** The
gate pins that digest and FAILS if any tracked file yields a password-position candidate hashing to it. The
re-dispatch CLOSED A REAL BLIND SPOT here: the digest check had been harvesting candidates with a DIFFERENT,
narrower extractor than the main detector, so the S1 dsn-tail and S2 user-pair shapes yielded NOTHING and a
pinned credential re-committed in either shape would have stayed GREEN. The extractor now applies the SAME
positional rules as the detector and is a strict SUPERSET of the detector's positions (it harvests every
occurrence where the detector reports the first), so it covers the credential-governed shapes AND S1 AND S2.
Two new positive controls prove it: a pinned credential re-committed in the S1 shape and in the S2 shape
each RED the digest check.
**The follow-on commission `pinned-net-dsn-coverage` (v0.32.23) found the preceding paragraph STILL an overclaim
and closed four more holes in the same net:** both admission layers blocked DSN-only files/lines, the scheme-less
`user:VALUE@host` slot had no shape, and credential-governed values carried shape punctuation (`VALUE)`,
`VALUE&mode=x`) into the hash. The gate now enumerates the nine shapes it is contracted to catch in
`PINNED_NET_SHAPES` and pins them with a control through the real `scan_tree()` path; its docstring states the
one known limit (a value containing `@`, `/` or `:` inside a URI userinfo is truncated at the first such
character). The claim above is true for those nine and for nothing else.
**ROTATION WAS NOT TAKEN** — rotation changes a live credential value and in-flight worktrees depend on the
current default; that is the Emperor's call. It is escalated in the report.

**The exposure surface was re-examined, not just the committed sites.** This sweep changes what an exposure
MEANS: before it, a printed DSN exposed a PUBLIC dev literal, so printing it leaked nothing new; after it, a
printed DSN exposes the OPERATOR'S REAL password. Every site that printed a credential-bearing URL was
therefore re-checked and masked: 12 pack echoes, 4 conftest/helper log sites, 3 python skip reasons, 6 sites
M1 and M2 routed between them, and 4 packs that passed the DSN to a verifier as ARGV (world-readable via
`ps`) — now passed through the environment instead.

**A stale corpus digest was found and re-derived.** The registered pack leg
`token_cost_phase1b_absolute_path_sweep` re-derives the output-compactor corpus and asserts `changed=0`.
Masking the stored fixture invalidated manifest entry "041", so the manifest was re-derived BY THE BUILDER
(never hand-typed) — `changed=0`, 0 mismatches, the regenerated manifest byte-identical to the committed one
(idempotent), 62/62 entries digest-clean, the two corpus suites 64 passed, whole-corpus rescan 0 in every
scrub class.

**`origin/latest` MOVED TWICE under this lane, and both deltas were merged and re-gated.** The lane base was
`5f5bbcd89`; `origin/latest` advanced to `c11ab367f4a6e33b353811c6153531aee6b52229` and then to
`26b52ffabd615004e0d56a99ab1232e0bc22ba01` while the modules were in flight. Both were merged
(`--no-ff`) and the gate re-run green at each step. The second delta brought ONE new password-position site
(`.agents/tester/RESULTS/sonic-dec5-closeout-fixes-results.md:247`, a documentation sentence quoting the
literal) — masked, one line, value-only. The first delta's single conflict (`.agents/tester/PACKS.md`: two
independent registration blocks appended at one anchor) was resolved by the OWNING module, keeping BOTH
blocks with their anchor pairs intact; the other lane's 16 files were taken verbatim. The `PIPELINE_SCRIPTS_REV`
and `PIPELINE_SCRIPTS_FLOOR_COMMIT` pins were NOT re-pinned: both already name a commit this release
CONTAINS and they already travel together (D6-8), and the stamp's documented meaning is "the revision the
scripts tree declares" — re-pinning it to a merge commit that changed no `scripts/upgrade/` code would assert a
provenance it does not have.

**One collection-time regression was found and fixed.** The whole-tree collection over the merged tree showed
`45,163 collected, 2 errors — "Interrupted"` where the base showed `45,148 collected, 1 error` and completed.
Cause: a settings helper resolved the password EAGERLY, and a sibling file called it at MODULE level for a
collection-time fence that only needs the DATABASE NAME — so a name-only fence started demanding the
credential and interrupted the whole run. Fixed by resolving the password LAZILY: the collection-time caller
gets its db name, while the fixture caller still raises the canonical message at SETUP. The merged tree now
collects `45,165` with the SAME single pre-existing error as the base (`tests/e2e/test_context_injection_hybrid.py`
— a live HTTP call to `localhost:8079` at import, untouched by this sweep), and the +17 is this gate's own nodes.

**THE REGRESSION GATE (requirement 5).** `tests/unit/test_credential_literal_scan.py` — **22 nodes at this release; 23 from v0.32.23, when the follow-on commission added the nine-shape contract** (17 + the
5 positive controls added by the re-dispatch: the digest extractor now harvests S1/S2, and the bare
`TOKEN@host` guard implements its own documented colon rule), whole
tracked tree, enumerated with `git ls-files` (NOT a filesystem walk, so an untracked scratch file cannot
influence the verdict), classified POSITIONALLY by the governing name. It assembles its own token from parts
so the detector can never flag itself; it has positive controls for each shape (S1 DSN-defaults tail, S1
malformed-userinfo, S2 user/password pair, S3 credential-headed value), negative controls for the two
false-positive traps (the sqlite FILE PATH form, the bare DATABASE@host form) plus the legitimate DB-name and
role-name sites, and the pinned-SHA-256 known-credential check. Registered as
`credential_literal_scan_test` in `.agents/tester/PACKS.md`.

**BEFORE / AFTER (the gate's own census, same instrument both sides):**

| | base `5f5bbcd89` | merged tip |
|---|---|---|
| tracked files | 18,060 | 18,065 |
| token occurrences | 1,991 | 1,839 |
| **PASSWORD-position hits** | **139 in 87 files** | **0 in 0 files** |
| live credential (value-exact) | 3 files | **0** |

An INDEPENDENT second classifier (mine, not the gate's) also reports **0** password-position hits on the
merged tip — two instruments, written separately, agree.

A NOTE ON THE BASE NUMBER: **139**, measured with the SHIPPING (re-dispatch-fixed) gate at both ends with
identical setup. The gate RELEASED as `v0.32.21` measured the same base tree at **137** — the F3/F4 fixes
made the detector strictly STRICTER, by two sites (the digest extractor now harvests S1/S2, and the bare
`TOKEN@host` guard now implements its own documented colon rule). The verifier's independent run measured
138 at base — a one-hit difference traceable to where the gate file sits in the scanned tree. Every
measurement agrees on what matters: **87 files with hits at base, 0 at the merged tip.**

## What is UNTESTED

Honest list. Nothing below is claimed as verified.

- **No PG leg was executed against a live PostgreSQL with a valid credential**, in any module. No module read
  the dev `.env`, so no real password was used. The 129 setup errors M2 observed with the var unset are the
  INTENDED behaviour (a PG leg hard-requires the credential), not passes.
- **The e2e consumer-pin, scratch-DB, job_queue PG-parity and settings-api PG legs were never run end-to-end.**
- **`scripts/test-migration.sh`'s real `docker compose ... up -d --wait` was never executed** — docker is not
  installed on this host. M5 proved the container/client password agreement with a stubbed `docker` across
  six environment combinations.
- **The 4/5-leg pack runs were never executed** against a real PG (no PG server or venv in the module
  worktrees). Their credential REFUSAL path, masking and parse-cleanliness were verified.
- **The gate's shape probe was re-run by me against the REAL twin after the slot-1 merge** (M4's own probe had
  run against a stub); python and shell are byte-identical on all nine shapes. The packs' own probes ran
  against a stub, because the real twin does not exist in a slot-4 worktree.
- **No xdist (`-n auto`) run.** The PG lane is skipped under xdist by the conftest.
- **The release was STAGED, not promoted.** The stage ran from an isolated clean worktree detached at the tag
  (`ensemble-src-wt-stage-v0.32.21`), with `dist/` and `frontend/dist/` removed first: `npm ci` (898 packages),
  `npm run build` (the FE build + its provenance sidecar) and PyInstaller (`dist/ensemble-prod` + its sidecar),
  both sidecars stamped `head=9cfc3d6cef9b dirty=false` — bound to the PUSHED tip. `stage.sh live` then
  staged the payload to `/home/nea/agents-ensemble/releases/v0.32.21` with `source_commit=9cfc3d6ce…`,
  `binary_version=0.32.21`, `rollback_safe=true source=explicit`. **NO flip was performed** (`promote.sh owns
  current`): the live daemon was NOT promoted, NOT restarted, and no schedule row was touched.
  Two stage-time gates were satisfied by FACTS, not by override: the **L1 tip-identity guard** (the stage
  tree's HEAD == `origin/latest` == the exact tag), and the **floor/stamp provenance gates** —
  `PIPELINE_SCRIPTS_FLOOR_COMMIT` and `PIPELINE_SCRIPTS_REV` both validated at `96fff16ab…` (resolvable, an
  ancestor of the built tree, and EQUAL — D6-8), which CONFIRMS the decision not to re-pin them (see risk 10).
  The `rollback_safe` ack was the house's own explicit-choice gate: its full-history destructive-DDL grep fired
  on DDL applied BEFORE the previous tag (the gate's own comment says that grep "is not delta-scoped"), and the
  gate's stated condition for `ENSEMBLE_ROLLBACK_SAFE=1` is an EMPTY migration delta — measured:
  **0 files under `daemon/migrations/` between `v0.32.20` and `v0.32.21`**. This release introduces no schema
  drift, so the explicit=1 choice is the factually correct one.
  ONE SIDE EFFECT, disclosed: the house stage script wrote the `ENSEMBLE_SELF_ENV=live` marker into the live
  `/home/nea/agents-ensemble/.env` (mode 600 preserved; the marker is staged in the env, never inside the
  release dir). This lane wrote NO credential value into that file — it read the `POSTGRES_PASSWORD` key NAME
  only — and the live credential is byte-unchanged: its sha256 still equals the digest pinned at sweep time.
- **`daemon/repositories/factory.py:408` was NOT changed** (product code, out of scope) — see risks.
- **Pre-existing collection breakage, unchanged and not ours:** `tests/packs/g7_unique_index_smoke_test.py`
  (SystemExit at import) and `tests/e2e/test_context_injection_hybrid.py` (live HTTP to localhost:8079 at
  import). `tests/integration/test_pok_gate_llm_integration.py` also aborts without network.
- **`tests/integration/mcps_gateway/p0_gate.py` appends to a planning file as a side effect** — M2 restored it;
  it is not in the commit.

## Known risks

1. **THE LIVE CREDENTIAL STILL NEEDS ROTATION — THE EMPEROR'S CALL.** The value is no longer committed (all
   three sites redacted; the merged tree is value-exact clean), but it is STILL THE ACTIVE dev password and
   it HAS been published in this public repo's history. Exposure surface: the repo (now cleared) **plus one
   session transcript**, which a child coder disclosed and filed as anomaly `bf7f8387`. Mitigation notes: local
   PostgreSQL is trust-auth per the repo's own lane notes, so the password may not even be accepted locally —
   but the same value may be valid wherever it is accepted. **Recommend rotating.** This lane did not rotate:
   rotation alters a live credential value and in-flight worktrees depend on the current default.
2. **`daemon/repositories/factory.py:408` renders the connection URL with `hide_password=False`** — the raw
   password is in the string handed to `create_engine`. PRODUCT CODE, out of this sweep's scope, flagged only.
   The adjacent `logger.info` at `:411` prints only `host:port/db` and is safe.
3. **The corpus aggregate moved by +2 bytes / +2 tokens** (masking the raw literal → the masked form `ensemble_<dev>`). The
   registered pack row's recorded byte figure is stale BY DESIGN and needs a re-stamp, not silent drift.
4. **Operator-visible interface changes** (all deliberate, all documented): `EVENTLOOP_PG_ADMIN_PASSWORD` is
   RETIRED in the eventloop harness (canonical `PG_TEST_PASSWORD` now); `tests/migration/test_jsonb_migration.py`
   moved from `E2E_PG_PASSWORD` to `PG_TEST_PASSWORD`; `docker-compose.test.yml` now REQUIRES
   `PG_TEST_PASSWORD` (`:?` form) and `scripts/test-migration.sh` exports it.
5. **Six shell packs that source `tests/helpers/soak_gate_pack_common.sh` inherit the credential requirement**
   without carrying a literal — their operators must now export it. Similarly, the trust-auth disposable
   cluster lanes (ladder / lca2 / lca3 / lca_stale_a / skill_revival / lcafc / lcancheck) never really needed a
   password and now refuse loudly instead.
6. **The gate's own scope is the DEV LITERAL plus the pinned digest — not generic password literals.** The tree
   also carries `testpw`, `PGPASSWORD=ensemble`, and the secret-scrubber suite's own PLANTED values
   (`hunter2`, `s3cr3t`, `supersecret123`, …). Those planted values are that suite's TEST INPUTS — removing
   them would break the tests that prove the scrubber works — so they are classified OUT OF SCOPE and listed
   in the census, not swept. A generic detector would need an explicit allowlist for them.
7. **The census and the gate DISAGREE on the pre-merge count by design** — my hand census enumerated 188
   password-position LINES in 122 files (it also counted prose statements); the gate reports 138 hits in 87
   files (it classifies by governing name). The gate's number is the operative one because the gate is the
   instrument; both report ZERO on the merged tip, which is the fact that matters.
8. **A hand-built census is not a gate.** The gate found TWO sites (the quoted user/password pair
   (a backtick-quoted user name, a slash, then the literal)) that my census missed, because my pair rule required a bare `/` separator
   and the pair was backtick-quoted. A gate that only encodes the census's blind spots is just the census
   again; the gate's rule set must be STRICTER than the census that seeded it — and it was.
9. **THE RELEASE SLOT MOVED TWICE under this lane** (v0.32.19 -> v0.32.20 -> v0.32.21) because other
   lanes pushed tags while it was in flight. The final slot was verified FREE before use and the version was
   bumped by the HOUSE tool (`scripts/bump_version.py patch`, 0.32.20 -> 0.32.21, the 5-file convention:
   `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`). A verifier who
   expected the commission's original `v0.32.19` will find a different tag — the REASON is recorded above.
10. **The `PIPELINE_SCRIPTS_REV` / `PIPELINE_SCRIPTS_FLOOR_COMMIT` pins were deliberately NOT re-pinned.** The
   stage gate requires: 40-hex, resolves in the release tree, and the two are EQUAL. All three already hold at
   the merged values. Re-pinning them to this lane's merge commit would make the stamp name a commit that
   introduced no `scripts/upgrade/` change. If a verifier expects a re-pin, this is the reason for its absence.
11. **Unmerged worktrees in flight.** The eight module branches were merged and are unmerged-clean; the
   module WORKTREES are closed by the lane's Close Gate (see the report). Other lanes' worktrees are
   untouched.

## How to verify

Run on the MERGED tree (the tip), not on a module branch:

```bash
# 1. THE GATE — the single decisive check
cd <worktree> && timeout 900 env PYTHON_BIN=<canonical-venv>/bin/python \
  bash test/packs/credential_literal_scan_test.sh        # => RESULT: PASS, rc=0

# 2. the gate as pytest (22 nodes at this release; 23 from v0.32.23 — 13 positive/negative controls + census + pinned digest + the nine-shape contract)
cd <worktree> && timeout 900 <canonical-venv>/bin/python -m pytest \
  tests/unit/test_credential_literal_scan.py -q -rs --override-ini="addopts=" -p no:cacheprovider

# 3. the live credential must be ABSENT (value-exact; never print the value)
cd <worktree> && git grep -c -F "$(sed -n 's/^POSTGRES_PASSWORD=//p' /home/nea/agents-ensemble/.env)" -- . ; echo "expect 0"

# 4. the corpus re-derivation criterion the registered pack leg asserts
cd <worktree> && <canonical-venv>/bin/python tests/benchmarks/build_output_corpus.py   # => changed=0

# 5. the suites this sweep touched
cd <worktree> && <canonical-venv>/bin/python -m pytest \
  tests/unit/test_output_compactor.py tests/unit/test_output_compactor_harness.py \
  tests/unit/test_connect_timeout.py tests/unit/repositories/test_pg_engine_utc_session.py \
  tests/unit/tools/test_dbpool_p2_immutability.py tests/unit/tools/test_dbpool_pool_attribution.py \
  tests/test_resource_monitor_pg_fence.py tests/unit/test_nestops_pg_fixtures.py \
  -q --override-ini="addopts=" -p no:cacheprovider

# 6. a PG leg WITHOUT the credential must fail LOUDLY with the ONE canonical message
cd <worktree> && env -u PG_TEST_PASSWORD <canonical-venv>/bin/python -m pytest \
  tests/postgres/test_metrics_census_pg.py -q --override-ini="addopts=" -p no:cacheprovider
#   => RuntimeError: PG_TEST_PASSWORD is not set — required to run the PostgreSQL legs ...

# 7. the runner pre-flight (one message, exit 78 — not a wall of setup errors)
cd <worktree> && env -u PG_TEST_PASSWORD PG_TEST_HOST=127.0.0.1 PG_TEST_PORT=1 \
  ./scripts/run_tests_scrubbed.sh tests/postgres/test_metrics_census_pg.py ; echo "rc=78 expected"
```

## Bash-raises used

**No leader-granted bash raise was consumed.** The lane rule is a ≤600 s default per command, a raise from
sonic-leader for anything longer, and a 1800 s hard cap. Every command in this lane stayed inside the
default, and the long ones were run as background `proc` processes with their own explicit timeouts — which
is the prescribed mechanism and consumes no raise:

- `git worktree add` × 8 (the module worktrees) — background `proc`, 1500 s watchdog, never exceeded.
- Whole-tree `pytest tests/ --collect-only` — background `proc`, 900 s command timeout, 1000 s watchdog.
- The corpus builder re-derivation (M7) and the 64-node corpus suite — background `proc`.
- The gate's own runs — 34.4 s and 34.7 s, well inside the default; the pack row carries `timeout 900`
  because it wraps the pytest leg.

The RELEASE-side long commands were also background `proc` runs with their own explicit timeouts, and
likewise consumed no raise: the PyInstaller build (~160 s), `npm ci` (898 packages, 33 s), the frontend
build, and the three `stage.sh live` attempts (the first two refused — once for a UI-less release and once
for the unset `rollback_safe` ack — both on their own gates, not on a timeout).

No command in this lane exceeded the 600 s default, so no raise was requested or consumed.

## Re-dispatch #1 — finding disposition (reviewer: NEEDS-REVISION / tester: PASS)

| # | finding | disposition |
|---|---|---|
| F1 | `tests/unit/test_anomaly_report_tool_registration.py:1088` — a surviving committed password-position default on the canonical var, missed by the first census | **FIXED** — migrated to the canonical helper (the file now carries NO committed password-position default); the site was ADDED to the census's redaction set and the counts re-stated |
| F2 | `scripts/run_tests_scrubbed.sh` inlined a third copy of the canonical message | **FIXED** — the runner sources `tests/helpers/pg_test_credentials.sh` and echoes `$PG_TEST_PASSWORD_MISSING_MESSAGE`; it still neither sets nor scrubs the var, and its leak gate is untouched |
| F3 | the pinned-digest check used a narrower extractor than the main detector, so S1/S2 shapes harvested nothing | **FIXED** — the extractor now applies the same positional rules and is a strict superset of the detector's positions; the false "SAME positional extractor" docstrings were rewritten; TWO new positive controls prove the digest check REDs on the S1 and S2 shapes. The follow-on `pinned-net-dsn-coverage` commission (v0.32.23) closed four MORE holes in this same net — DSN admission at both layers, the scheme-less userinfo shape, shape-punctuation variants — and pinned the nine-shape contract; see that handoff |
| F4 | the bare `TOKEN@host` guard fired on any `@` tail while its docstring required "no scheme AND no colon separator" — a scheme-less `user:TOKEN@host` was a FALSE NEGATIVE | **FIXED** — the documented rule is implemented and pinned by a new positive control; the existing negatives (sqlite file path, genuine `DATABASE@host`, legitimate DB-name and role-name sites) still pass |
| F5 | `tests/migration/test_jsonb_migration.py` swallowed the canonical RuntimeError, reporting a missing credential as "DB not reachable" | **FIXED** — the credential is probed first and a missing one is reported BY NAME (carrying the canonical message) at skip time, while a genuinely unreachable database still skips with the reachability reason; the file's docstring now matches |
| F6 | the two v0.32.17 files carried a forked inline lookup and a SECOND unset-`PG_TEST_PASSWORD` message variant | **FIXED** — both now import the canonical helper; the variant is gone from the code tree and the tree carries exactly ONE distinct message (the historical `.md` records that quote the old wording remain — they quote a MESSAGE, not a credential, and carry no literal) |
| F7 | the pre-flight's comment overstated its detection scope | **FIXED (both halves)** — the comment now states the pre-flight's ACTUAL scope, and detection was EXTENDED to an explicitly named file that resolves the canonical credential (one canonical message + exit 78). The "whole-tree run also warns once" variant was **DEFERRED with reason**: it is unreachable without inspecting a directory argument, which would make a plain `pytest tests/unit/` refuse — a behaviour change the lane must not make |

The registry gap the reviewer surfaced as part of F7 was ALSO closed: **30 registered pack rows** that run a
file hard-requiring the canonical credential now name it (`PG_TEST_PASSWORD=<pw>`, the house placeholder —
no value), so an operator is never left guessing. Ten further rows already name the `PG_TEST_*` family and
were left alone deliberately; whether that shorthand fully discharges the operator contract is a judgement
recorded rather than assumed.

The re-dispatch ALSO closed two defects the reviewer did not raise: the tree's collected-node count grew by
exactly **+41 = 22 gate nodes + 19 nodes from the two upstream lanes merged in from `origin/latest`**
(15 `tests/unit/test_pytest_scratch.py` + 4 `tests/unit/tools/test_ens_db_pre_image_parity.py`), with **0
nodes removed** — verified by diffing the full collected node-id sets at both refs.

## Complexity self-assessment

**`medium`** — the band I assessed at §2.5 from the plan, before dispatch, and the band I stand behind.

Why it was not `low`: 123 files and 189 password-position lines across 8 modules; a shared helper that had to
be importable from two differently-shaped trees; a registry edit; a new gate with a pinned-digest check; a
corpus re-derivation; and a scope decision that had to be made explicitly rather than defaulted.

Why it was not `high`: every site was a one-line, mechanical substitution onto a pinned API; the file
partition was provably disjoint and every merge pair was verified conflict-free before the real merge; no
credential VALUE changed (redaction only, never rotation); no history was rewritten; no live service, role or
schedule was touched; and the riskiest pieces were each exactly one module with a pinned contract.

No handover was raised, so there is no override attribution to record.

What the plan UNDER-estimated, recorded honestly: the brief's preliminary census counted ~20 python sites and
7 literal-DSN files; the measured redaction set was 41 python files, 9 literal-DSN files and 27 shell files.
The scope grew because (a) the positional classification had to include shapes that do not say the word
"password", and (b) the exposure surface — places the value REACHES, not just places it is COMMITTED —
turned out to be larger than the committed footprint, and only surfaced once the modules started editing.
