# Lessons & Findings: Never-Dispatched Husk Recovery Gate (2026-11-29)

**Lane:** `fix/never-dispatched-husk-recovery` @ `db2db6a5f01de1a683c23a03448f9cb83f2b019f`
**Base:** `5cc5912f706fda7cc2793973aaf8521aceec19d1`

## 1. Scratch PostgreSQL Semantic Drift in `append()` Echo Detection
- In `daemon/repositories/husk_recovery/repository.py`:
  `HuskRecoveryLedgerRepository.append()` relies on `result.rowcount == 0` to detect an `INSERT ... ON CONFLICT DO NOTHING` echo.
- On PostgreSQL with psycopg3 / SQLAlchemy, `execute()` on a conflict-suppressed insert returns `rowcount = -1` (undefined rowcount), so `result.rowcount == 0` never evaluates to True.
- The partial UNIQUE index on `(idempotency_key) WHERE idempotency_key IS NOT NULL` properly guarantees write-once storage in PostgreSQL (the second insert is a true no-op at the DB level, and only 1 row is stored), but the Python method returns `"written"` instead of `"echo"`.
- **Lesson for skill-keeper / repository maintainers**: In PostgreSQL dialect, echo detection should either query `SELECT EXISTS` or check `RETURNING id` rather than relying on `result.rowcount == 0`.

## 2. DDL vs SQLModel Schema Divergence on PostgreSQL
- Migration `20261128_132500_create_husk_recovery_ledger.sql` defines `evidence TEXT` and `detail TEXT` (SQLite-canonical).
- The SQLModel model `HuskRecoveryLedger` defines `evidence` and `detail` as `JSONBType` (yielding JSONB on PostgreSQL under `create_all`).
- When tables are materialized via raw SQL migration on PostgreSQL, `detail` is stored and returned as a JSON string, whereas via `create_all` it is returned as a parsed dict.
- Tests must tolerate either representation when querying PostgreSQL tables created via migration DDL.

## 3. Node Count Evolution Across Commits
- The initial registration in `PACKS.md` at freeze `e9d284d55` listed D1 at 142 nodes and D3 at 183 nodes.
- At commit `db2db6a5f`, D1 grew to 143 nodes (+1 in `test_dispatch_loss.py`) and D3 grew to 190 nodes (+7 in `test_husk_recovery_tick_acts.py`).
- Slicing proofs in pack scripts must be dynamically aligned with the frozen commit's real `--collect-only` counts to avoid vacuous or drifting assertions.

## 4. Tree-Neutral Base Verification Discipline
- In Proof 10 (root task failure loud and terminal), running `tests/unit/services/test_error_report_root_branch.py` against base `5cc5912f7` cleanly produced an `AssertionError: assert 'running' == 'error'` (1 failed, 4 passed, 3 skipped), proving non-vacuity and genuine symptom resolution.
- In Proof 1 (Gate 0 by-design split), because the test imported HEAD-only modules (`daemon.services.dispatch_intent`), running against BASE produced an `ImportError`. Inspecting `daemon/tools/instance_read.py` confirmed 0 occurrences of by-design logic at base, and at HEAD the assertion `count == 0` cleanly verifies that the 4ae353b5 shape is classified as `BY_DESIGN_IDLE_INFERRED` rather than a husk.
