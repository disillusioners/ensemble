# Release Notes — never-dispatched-husk-recovery (giter stage input)

Lane: `fix/never-dispatched-husk-recovery` @ `5cc5912f7` → HEAD (lane tip `e9d284d55` + the D-1..D-5 commits) · Stage-only, no promote. This file is the giter's stage input for the migration census + `rollback_safe` reasoning (POK `land-02` + `finalize-merge-push-ceremony`). The lane's own plan set lives in `.agents/shared/planning/never-dispatched-husk-recovery/`; `seam-d-ops-closeout.md` §4 is the same census in compact form.

## 1. Migration census (MEASURED, not recalled)

Command: `git diff --name-only 5cc5912f7..HEAD -- daemon/migrations/versions/` ⇒ **exactly TWO lane migrations**. The spawn-time note that listed THREE migration files counted against the MOVED `origin/latest` (`3b71dd0c3`, which advanced past the lane's base `5cc5912f7` after the lane was cut): the file `20261127_000001_add_schedule_execution_redrive_columns.sql` is NOT in this branch — it belongs to the receipt-truth/scheduler lane (commit `1cafcc2c2`, present at `3b71dd0c3`, absent at `5cc5912f7` and at HEAD). It is NOT one of this lane's migrations and must NOT be staged as such.

| # | File | What it creates | UP / DOWN |
|---|---|---|---|
| 1 | `daemon/migrations/versions/20261128_132500_create_husk_recovery_ledger.sql` | NEW table `husk_recovery_ledger` (append-only decision substrate shared by the intake side — `kind='loss'` — and the recovery lane — observe / act / refusal rows) + 3 indexes (instance/created, kind/created, UNIQUE idempotency_key WHERE NOT NULL) | UP: `CREATE TABLE IF NOT EXISTS husk_recovery_ledger` (19 TEXT/INTEGER columns: `id`, `created_at`, `boot_id`, `engine_job_id`, `kind` CHECK 8 kinds, `instance_id`, `agent_id`, `parent_id`, `source_id`, `identity_key`, `intent_kind`, `classification` CHECK 18 codes, `rule`, `evidence`, `actor`, `action`, `outcome`, `idempotency_key`, `attempts` INTEGER NOT NULL DEFAULT 0, `error_class`, `detail`); the 3 `CREATE INDEX IF NOT EXISTS`. DOWN: `DROP INDEX` ×3 (reverse order) then `DROP TABLE` |
| 2 | `daemon/migrations/versions/20261128_142000_add_processed_message_payload.sql` | 5 NEW NULLABLE columns on `processed_external_messages` (the tri-state spool): `payload` (JSONB — NULL after a delivery commit, R1), `state` (TEXT NOT NULL DEFAULT 'enqueued'), `instance_id` (TEXT), `updated_at` (TEXT), `edit_token` (TEXT) | UP: `ALTER TABLE processed_external_messages ADD COLUMN` ×5 (`payload JSONB`, `state TEXT NOT NULL DEFAULT 'enqueued'`, `instance_id TEXT`, `updated_at TEXT`, `edit_token TEXT`). DOWN: `DROP COLUMN` ×5 in reverse order |

The `known_schema_gen` / migration head is the giter's to re-derive at the tip (other lanes may have landed first — the number is perishable; seam-d §4 states "the giter re-counts at the tip"). The lane's `edit_token` column (P0.2) did NOT force a separate migration — it rides column #5 of migration #2.

## 2. `rollback_safe` reasoning (for the stage manifest / journal)

The lane's delta is additive-only, and the whole delta since the prior tag (`v0.31.61`) must be additive-only for `ENSEMBLE_ROLLBACK_SAFE=1` to be legitimate (blueprint rule — the giter runs the FULL-HISTORY DDL grep over the merged range, not just this lane's files):

1. **One NEW table** `husk_recovery_ledger` + its 3 indexes. No DROP, no ALTER of an existing column, no rename, no data rewrite.
2. **Five NEW NULLABLE columns** on an existing table (`processed_external_messages`) — `payload`, `state`, `instance_id`, `updated_at`, `edit_token` — each with a default (`state` defaults `'enqueued'`) that old binaries ignore.
3. The ledger's `kind` / `classification` vocabulary is enforced by table-level CHECK constraints (8 kinds, 18 classifications) — fail-closed at the DB; a NULL classification passes (the intake loss row carries none); the old binary references neither the new table nor the new columns.
4. `rollback_safe=true` reasoning: rolling back loses only the lane's ledger rows and spool state — never user data, never an existing column, never an existing table. Each migration's `DOWN` drops only what its `UP` created (indexes then table, in reverse order; columns in reverse order). The old binary never references the new table/columns ⇒ fix-loss-only.
5. Legitimacy caveat: `ENSEMBLE_ROLLBACK_SAFE=1` is legitimate only when the WHOLE delta since the prior tag is additive-only — the giter runs the full-range DDL grep over the merged range, not just this lane's two files. (The other lanes that may have landed first — e.g. the scheduler-redrive migration `20261127_000001` — are theirs to classify.)

## 3. Notes for the giter (mirroring seam-d §5 checklist)

- Pre-flight: worktree porcelain clean except intended files; targeted `git add` only (no `-A`).
- Re-fetch origin BEFORE the merge commit; merge into `latest` (conflict ⇒ keep-both, REPORT the hunk, never force-push); push `latest` AND the feature branch (plain only).
- Version slot (PERISHABLE): re-verify the 4 version files on origin/latest + tag (local AND remote) + live releases/ — THEN write the CHANGELOG heading.
- Bump 4 files (`pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` — non-idempotent; `bump_version.py` runs `uv sync` after edits).
- CHANGELOG: the `[Unreleased]` entry already written (commit `d9df0681e`) gets its `## [vX.Y.Z] — <date>` heading at bump; post-merge heading-order check.
- Tag (annotated) at the tip; push the tag; stage from a CLEAN dedicated worktree at the tip (POK `land-02` order: merge → push latest → push tag → THEN stage; stage.sh L1 tip-identity = HEAD == origin/latest == tagged commit).
- e2e against the STAGED artifact (post-push); frozen-binary smoke pins `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` explicitly.
- STAGED ONLY — report "ceremony-ready"; the Emperor's promote is a separate act. Record staged version + sha + tag in the lane's KV/POK per house habit.
- Plan set (`seam-a..seam-e`, `plan-overview`, `evidence`, `test-strategy`) rides the lane commit per house precedent — giter confirms at finalize.
- `work_status.py` full-file seal: any legitimate future edit must re-stamp `_BASE_MINUS_TWO_SHA256` in `tests/unit/services/test_husk_b3_work_status_pin.py` in the SAME commit (see `docs/runbooks/husk-recovery-lane.md` §13) — a reviewed change, never a reflex.
- The 6 named `test/packs/husk_recovery_*.sh` pack scripts were NOT landed by this lane (verified: `git diff --name-only 5cc5912f7..HEAD -- test/packs/` is EMPTY) — the tester gate's first act. The PACKS.md rows (commit `2b5b79212`) register the measured file sets with direct pytest invocations and disclose the gap.
- The PG integration legs (`tests/integration/test_husk_recovery_ledger_pg.py`, `test_husk_recovery_engine_tick_pg.py`) were NOT landed either — registered as a gap in PACKS.md, counts `n/a (PG — not landed)`.
