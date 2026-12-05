# Sonic tester results — credential-literal sweep (independent verification)

## Verdict
TEST: PASS

## Packs / suites run (merged tip 8abfb8c39)

1. Gate pack: `test/packs/credential_literal_scan_test.sh`
   - command: `timeout 900 env PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python bash test/packs/credential_literal_scan_test.sh`
   - RESULT: PASS, rc=0, 17/17 nodes passed (35.14s)
2. Gate as pytest: `tests/unit/test_credential_literal_scan.py`
   - 17 passed (33.42s), rc=0
3. Gate RED proof (independent, scratch worktree at merged tip, one tracked file modified with `password = "ensemble_<dev>"`):
   - 1 FAILED (test_zero_credential_hits...), 16 passed; gate reports the offender. Scratch worktree removed; tracked tree untouched.
4. Touched suites (claim 5):
   - tests/unit/test_output_compactor.py: 44 passed
   - tests/unit/test_output_compactor_harness.py: 20 passed
   - tests/unit/test_connect_timeout.py: 9 passed
   - tests/unit/repositories/test_pg_engine_utc_session.py: 23 passed
   - tests/unit/tools/test_dbpool_p2_immutability.py: 6 passed
   - tests/unit/tools/test_dbpool_pool_attribution.py: 5 passed
   - tests/test_resource_monitor_pg_fence.py: 22 passed
   - tests/unit/test_nestops_pg_fixtures.py: 9 passed
   - total 138 passed
5. Corpus builder: `tests/benchmarks/build_output_corpus.py` -> entries=62 changed=0
6. Loud-failure (unset PG_TEST_PASSWORD):
   - tests/postgres/test_metrics_census_pg.py: 7 errors + 2 failures, canonical RuntimeError (see below)
   - non-PG legs pass with var unset: test_pg_engine_utc_session (23), test_dbpool_p2_immutability (6), test_dbpool_pool_attribution (5), test_nestops_pg_fixtures (9) — all pass
   - run_tests_scrubbed.sh pre-flight: rc=78, canonical message
7. Canonical message identical across 3 migrated files:
   tests/postgres/test_metrics_census_pg.py, tests/postgres/test_pg_session_utc_frame_pg.py, tests/integration/test_db_pool_idle_in_transaction_guard.py

## Value-exact live credential (POSTGRES_PASSWORD, 29 chars; value never printed)

- Merged tip (8abfb8c39): 0 occurrences / 0 files
- Base (5f5bbcd89): 3 occurrences / 3 files
  (.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-t0607-results.md,
   .agents/tester/RESULTS/2026-09-22-job-completed-result-arm-final-head-intent5.md,
   .agents/tester/RESULTS/2026-09-29-supervision-detection-boot-gate.md)

## Gate instrument before/after (same instrument both sides)

Instrument: `tests/unit/test_credential_literal_scan.py` scan_tree() (positional classifier).

- Base (5f5bbcd89): tracked files=18060, token occurrences=1991, PASSWORD-position hits=138 (87 files), DB-NAME=1282, PROSE=571
- Merged tip (8abfb8c39): tracked files=18075, token occurrences=1839, PASSWORD-position hits=0 (0 files), DB-NAME=1276, PROSE=563

The gate (positional, by governing name) is the operative number: the hand census (188 lines/122 files) also counts prose statements and uses a broader line-based rule; both report 0 on the merged tip, which is the fact that matters.

## Canonical message (quoted once)

"PG_TEST_PASSWORD is not set — required to run the PostgreSQL legs (export the password for PG_TEST_USER; the SQLite legs run without it)"

## Surface enumeration (PG-running surfaces)

| Surface class | Count | Status |
|---|---|---|
| Shell packs (M4 PG packs) | 25 | CHANGED — all reference PG_TEST_PASSWORD |
| Shell helpers (soak_gate_pack_common.sh, pg_test_credentials.sh, run_tests_scrubbed.sh) | 3 | CHANGED |
| Python PG sites (M2+M3) | 41 | CHANGED — resolve via canonical helper / conftest |
| PG family conftest | 1 | CHANGED — centralizes PG_TEST_PASSWORD |
| Compose + test-migration.sh + eventloop harness + test/-tree scripts | 5 | CHANGED |
| Already-set surfaces (pre-sweep) | 9 | SETS-ALREADY (not independently re-identifiable from diff; current tree shows all PG surfaces honour PG_TEST_PASSWORD) |
| Still-missing surfaces that can reach a PG leg | 0 | none found |

Pack registry: `credential_literal_scan_test` row present in `.agents/tester/PACKS.md` (tagged sonic); pack script present at `test/packs/credential_literal_scan_test.sh`.

## Not tested (and why)

- No live PostgreSQL leg executed (hermetic by design; no live PG server). PG legs with a real credential were not run; their credential-REFUSAL path, masking and parse-cleanliness were verified only.
- No xdist run; PG lane skipped under xdist by conftest.
- Docker compose up not run (docker not installed) — M5 stubbed-docker proof not re-run here.
- e2e consumer-pin, scratch-DB, job_queue PG-parity, settings-api PG legs not run end-to-end (need live PG).

## NEW reds inside blast radius

None. All hermetic runs green; the only reds observed are the intended credential-refusal errors when PG_TEST_PASSWORD is unset.
PY
echo written
---

## Addendum — re-dispatch #1 (lane `sonic/credential-literal-sweep`, 2026-12-05)

The verification wave above was run against the pre-fix gate (17 nodes). The reviewer returned
`REVIEW: NEEDS-REVISION` and the leader re-dispatched the lane with seven findings. After the fixes:

- The gate is now **22 nodes** (17 + 5 new positive controls): F3 (the pinned-digest extractor now
  harvests the S1 dsn-tail and S2 user-pair shapes — the SAME positional rules as the main detector,
  a strict superset of its positions), and F4 (the bare `TOKEN@host` guard now implements its own
  documented rule, so a scheme-less `user:TOKEN@host` is a PASSWORD position, not a name).
- The one value-mask in the RED-proof description above was masked by the lane (value-only, in place)
  so this evidence file does not itself become a credential-position site in the tracked tree.
- Re-measured with the SHIPPING gate, identical setup at both ends: **base `5f5bbcd89` = 139
  password-position hits in 87 files -> merged tip = 0 in 0 files** (tracked 18,060 -> 18,075;
  occurrences 1,991 -> 1,839). The gate released as `v0.32.21` measured the same base tree at 137 —
  the F3/F4 fixes made the detector strictly stricter, by two sites.
- Value-exact live credential: base 3 files -> merged 0 files. The 8 touched suites: 138 passed.
  Whole-tree collection: 45,189 collected, 1 error (the same single pre-existing
  `tests/e2e/test_context_injection_hybrid.py` live-HTTP error as base). Corpus re-derivation:
  `changed=0`.
