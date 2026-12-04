# HANDOFF — DEC-5 close-out: ens_db pre-image parity + disk-cleanup-fence plan home (v0.32.18)

**Lane:** sonic-developer (standard-path commission) · **Task:** `dec5-closeout-fixes` · **Base:** `origin/latest d9db17884cb52980af2e072eec854b99a12a7d63` · **Integration branch:** `sonic/dec5-closeout-fixes` · **Release:** `v0.32.18` (cut `17ed560604ad111a50749914aa57335cf5616eb5`; see Known risks for why not v0.32.17)

HANDOFF_PATH = .agents/shared/planning/sonic-team/dec5-closeout-fixes/HANDOFF.md

## Files touched across modules

**Module fix1-ens-db-returning** (sonic-coder `ae4076d4-f8c3-4840-aa80-07f506855217`, module tip `2d31d86ff`, merge commit `925facf7a` — slot 1):
- `daemon/tools/ens_db_tools.py`
- `tests/unit/tools/test_ens_db_pre_image_parity.py` (new, 13 tests collected)

**Module fix2-disk-cleanup-docs** (sonic-coder `f32ca6d3-3b5a-4a00-b309-4d5685ad9f08`, module tip `d9ca5e85b`, merge commit `2bee755b9` — slot 2):
- `.agents/shared/planning/disk-cleanup-fence/FINALIZE-RUNBOOK.md` (new)
- `.agents/shared/planning/disk-cleanup-fence/README.md`
- `.agents/shared/planning/disk-cleanup-fence/decisions.md`
- `.agents/shared/planning/disk-cleanup-fence/history-check.md`
- (DB-only, no repo file) live row `source_configs.source_id=34464b40-d1c1-42c7-9fee-78fed75610a5`

**Release cut** (giter `c4e5b02d-c52b-4ffd-a427-cb76a7a5ff24`, commit `17ed560604ad111a50749914aa57335cf5616eb5`):
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`, `daemon/tools/upgrade_tools.py`, `scripts/upgrade/lib.sh`

**Integration commits (mine):** `925facf7a` (merge slot 1), `2bee755b9` (merge slot 2), `3a913ccec` (merge `origin/latest ae6476c60` — the finalize-rule merge of the moved base).

**Foreign content disclosed (not this lane's work):** `31baef832` — `tests/test_prompt_approval_service.py`, `tests/test_prompt_version_resolution.py` ("promptver teardown … de-hardcode PG_TEST_PASSWORD"), committed onto this integration branch at 2026-12-04T19:40:21Z by an agent identifying as giter that this lane did not dispatch for that change. Byte-identical on both files to the parallel lane's shipped `a3dffde7a` (on `origin/latest`), so the finalize merge was clean. Anomaly `1deb3c9c-a4ac-4e33-979f-492d7993dd88`.

## What changed

**FIX 1 — `ens_db_repair_execute` DML pre-image capture (`daemon/tools/ens_db_tools.py`).**
- (a) PARSE: `_capture_pre_image_sqlite_safe` no longer swallows a trailing `RETURNING` into the shadow SELECT's WHERE. Before: `UPDATE t SET x=1 WHERE id=2 RETURNING *` built `SELECT * FROM t WHERE id=2 RETURNING * LIMIT 100` — PG rejects RETURNING in a SELECT. That is what the parse ACTUALLY did: the WHERE regex `\bWHERE\b(.*?)(?:;|$)` with DOTALL ran to end-of-statement, so RETURNING was glued onto the WHERE and the shadow SELECT failed. Now the capture stops at RETURNING (quote-parity aware; dollar-quoting/comments documented out-of-scope) and the shadow SELECT is `SELECT * FROM t WHERE id=2 LIMIT 100`.
- (b) TX SAFETY: the shadow SELECT runs inside `session.begin_nested()` (SAVEPOINT). On failure: ROLLBACK TO SAVEPOINT, the error is logged (no silent swallow), the OUTER transaction stays usable, the helper stays best-effort (`None`). Before: the except block logged and returned `None` with no rollback → on PG the tx was left ABORTED → the real UPDATE raised `InFailedSqlTransaction`.
- (c) STRUCTURAL: the dry-run DML branch now calls the SAME helper (same session/sql/engine) BEFORE executing the DML and emits an honest `PRE-IMAGE:` line ("N row(s) captured via the commit path's shadow SELECT" / "unavailable (+why)" / "capture could not run (exc)"). `None` is never reported as 0 rows. The DDL branch, nonce minting, the `previewed` audit row, `_write_audit_outcome`, `_rows_to_dicts` and `DRY_RUN_PREVIEW_ROWS` are untouched.
- (d) TESTS: `tests/unit/tools/test_ens_db_pre_image_parity.py` — parity (the SAME statement as dry-run and as commit invokes the helper on both paths; DDL-never-invoked scope pin), tx-usable (PG-abort-semantics stub: `begin_nested` used + rolled back, helper `None`, warning logged, next execute succeeds), parse (shadow-SELECT text pins incl. quoted-literal leg), preview (captured / unavailable / survives failed shadow).

**FIX 2 — disk-cleanup-fence plan home (docs) + live-row prose flip (operational).**
- Plan home verified: it lives in the git object store — added at `4bf02c122` on `feature/disk-cleanup-fence`; it entered `origin/latest` via merge `7d8161262` (2026-12-02, "upgrade-journal tear-proof Phase A"), and is present on `origin/latest` and `release/v0.32.16`. A fresh reader cannot find it on disk because: the canonical checkout `/home/nea/ensemble-src` is DETACHED at `bf4bfde6e` (predates `4bf02c122`); every release payload ships no `.agents/` at all; the stale local `latest` (`fd4acbaf1`) DOES carry it but is 147 commits behind and checked out by no worktree; the live install (0.32.15) has no `.agents/shared/planning/disk-cleanup-fence`.
- `FINALIZE-RUNBOOK.md` (318 lines) names the four procedural steps the plan left undefined — (1) merge-selection tie-break, (2) write mechanics, (3) token scope + post-condition, (4) authorization + fences — each with commands and outputs.
- Dated landed-notes (house correction convention — never silent deletion): `decisions.md` L13 "NO MERGE COMMIT EXISTS YET" → names merge `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4` (parents `c23c28ca` + `82c00c38`); the same file's D4 consequence; `history-check.md` L3-6. `README.md`: file-table row + dated §1 status + §3 four-steps pointer. Purely additive (359+/0−); pre-bind rulings kept intact.
- Live row (DB-only, AFTER the docs commit): `source_configs` row `34464b40-d1c1-42c7-9fee-78fed75610a5` (`central-maintenance-weekly-v2`, running), body = the `message` key of the config jsonb. The stale unresolved/branch-tip prose was flipped — spans L52-63, L305-315, L317-325 (line-count preserving, 799→799); **L303 `MERGE_SHA=8406f49474b73a7ae030fd81eb1a0a24aa45e0e4` and L304 `EXPECTED_BLOB_SHA256=01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0` are byte-identical** (integrator re-verified post-hoc, read-only: `UNRESOLVED PLACEHOLDERS`=0, `MUST STAY UNRESOLVED`=0, `<PENDING-FINALIZE>`=8, message sha256 `0a8824ed06e13d68584f8c44f52764ac9eeb4c17ec12b2c949983a598ecb05e4`). Single guarded UPDATE (`source_id` + both literal values in the WHERE; `name` guard added), `rowcount=1`, `jsonb_set(config,'{message}',…)`, `updated_at` NOT written. Pre-write dump: `/tmp/finalize-envelope-evidence-ZKVpJF/pre-write-message-fix2-prose-flip.txt` (mode 600, sha256 `cd5a4016…`).

**Release:** `v0.32.18` cut — version `0.32.16 → 0.32.18` at four sites + `uv.lock` (ensemble entry only; `uv lock --check` rc=0); `CHANGELOG.md` `## [v0.32.18] — 2026-12-04`; D6-8 re-pin: `PIPELINE_SCRIPTS_FLOOR_COMMIT` (daemon) == `PIPELINE_SCRIPTS_REV` (lib.sh) == `925facf7ac50b1bd3c4a1088d942efea8b75a2d1` (the step-1 merge commit of this cut). `3a913ccec` merges `origin/latest ae6476c60` (the moved base: the parallel lane's promptver teardown fix + its HANDOFF) per the finalize rule; gates re-run on the merged tree (84 passed, 4 skipped).

## What is UNTESTED

- **FIX 1 — real-psycopg PG abort/recovery of the savepoint guard.** No disposable PG was provisioned; the behavior is modeled by the PG-abort-semantics stub plus an empirical SQLAlchemy/SQLite `begin_nested` probe (failed shadow SELECT → savepoint rollback → outer tx usable). `ENSEMBLE_TEST_PG_URL` was never pointed at any live/dev DB (fence held).
- **FIX 2 — the envelope's own STEP 1/STEP 2 fence run.** Not executed (it would exercise the destructive sweep). The "still fail-closed" consequence of the 8 residual `<PENDING-FINALIZE>` command-template slots is reasoned from the untouched templates, not executed.
- **The live-row flip's effect on an actual weekly sweep run** — not exercised; the row was only read back (stable).
- **The foreign/parallel-lane promptver test files** were not re-run by this lane (content byte-identical to `a3dffde7a`; that lane owns their verification).
- **The release stage result** is recorded in the final report to sonic-leader, not here (this handoff is committed before the push by design).
- **Knowledge gap:** the plan-open `explore()` timed out (300 s) — no stored-experience distillation rode into the module briefs.

## Known risks

- **Module 1:** quote-parity mis-detection on dollar-quoted strings/comments degrades to a failed shadow SELECT → savepoint guard → honest `None` (best-effort contract intact; documented). `begin_nested` adds one SAVEPOINT round-trip per DML commit/dry-run; drivers without savepoint support degrade capture to `None` with a warning. The `PRE-IMAGE:` line is new agent-visible dry-run output (no consumer pins the exact preview text today).
- **Module 2:** the scheduler chain re-arm does a FULL-REPLACE read-modify-write of `config`; it preserves `message`, but a stale-read race could clobber the prose flip (weekly row, small window). The prior lane's `scope-pre/post.tsv` hashed `config::text` while its column names claimed `config->>'message'` (anomaly `d46acf30`, filed by the coder). **8 residual `<PENDING-FINALIZE>` command-template slots** (L337/339/341/360/374/597/599/601) still read `MERGE_SHA=/EXPECTED_BLOB_SHA256=<PENDING-FINALIZE>` — binding them is a re-bind (fenced); a verbatim run of those lines fails CLOSED (safe), and the runner must substitute L303/L304.
- **Release-slot collision:** the parallel lane `sonic/promptver-teardown-fix` published annotated tag `v0.32.17` → `ae6476c60`, a PRE-BUMP tree (pyproject `0.32.16`; POK `relgotcha-03` identity trap) — anomaly `4d1d87a3` (giter). This release therefore cuts `v0.32.18`; the interim v0.32.17 cut `43ab593e6` was amended into `17ed56060` (never pushed; unreferenced). Their in-flight stage worktree `ensemble-src-wt-stage-v0.32.17` was not touched; if it runs after this lane's push, its L1 tip-identity check will fail (latest moved) — the leader's call.
- **Foreign commit on this integration branch:** `31baef832` (see Files) — benign here (byte-identical to shipped content) but an ownership-boundary violation; anomaly `1deb3c9c`.
- **CHANGELOG steps `v0.32.16 → v0.32.18`** — the parallel lane's `v0.32.17` has no CHANGELOG entry in any tree; not this lane's to author.
- **Brief-context corrections (both verified):** (1) this lane's fix2 brief wrongly claimed the plan home was ABSENT from the stale local `latest` `fd4acbaf1` — it IS present there; (2) the commission's premise "reached origin/latest via merge `8406f494`" is imprecise — the plan home entered origin/latest via merge `7d8161262` (2026-12-02); `8406f494` carries it but introduced nothing on that path (empty diff vs both parents); `8406f494` remains the fence-blob anchor per the envelope.
- **Module report miscount:** fix1's report said "17 tests"; the suite collects **13** (verified `--collect-only`). The 84-passed/4-skipped gate is unaffected.

## How to verify

On the merged tree (`/home/nea/ensemble-src-wt-dec5-closeout`; pre-handoff tip `3a913ccec`):
- `git log --oneline -8` — expect: the handoff commit, `3a913ccec` (merge of `origin/latest ae6476c60`), `17ed56060` (v0.32.18 cut), `31baef832`, `2bee755b9`, `925facf7a`, `d9db17884`.
- Import fence: `/home/nea/ensemble-src/.venv/bin/python -c "import daemon.tools.ens_db_tools as m; print(m.__file__)"` → must print THIS worktree's path.
- Gate: `ENSEMBLE_TEST_PG_URL= /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_ens_db_pre_image_parity.py tests/unit/tools/test_ens_db_repair_idempotent.py tests/unit/tools/test_ens_db_tools_select_only.py tests/unit/tools/test_dbpool_txn_hygiene.py tests/unit/tools/test_ens_db_repair_audit.py tests/unit/tools/test_ens_db_repair_killswitch_r13.py tests/unit/tools/test_ens_db_repair_refuses_non_idempotent.py -q` → **84 passed, 4 skipped**.
- Parse proof (direct): call `_capture_pre_image_sqlite_safe` with a spy session on `UPDATE t SET x=1 WHERE id=2 RETURNING *` — the executed SQL must be `SELECT * FROM T WHERE id=2 LIMIT 100` (table uppercased by the pre-existing verb parse) and contain no `RETURNING`.
- Version/pins: `grep -n '^version' pyproject.toml` → `0.32.18`; `grep -n 'PIPELINE_SCRIPTS_REV=' scripts/upgrade/lib.sh` and `grep -n 'PIPELINE_SCRIPTS_FLOOR_COMMIT = ' daemon/tools/upgrade_tools.py` → both `925facf7ac50b1bd3c4a1088d942efea8b75a2d1`.
- Plan home: `ls .agents/shared/planning/disk-cleanup-fence/` (FINALIZE-RUNBOOK.md present); `git log --oneline --first-parent origin/latest -- .agents/shared/planning/disk-cleanup-fence/` → `7d8161262`.
- Live row (read-only; load the live env silently, never print values): `SELECT split_part(config->>'message', E'\n', 303), split_part(config->>'message', E'\n', 304), encode(sha256(convert_to(config->>'message','UTF8')),'hex') FROM source_configs WHERE source_id='34464b40-d1c1-42c7-9fee-78fed75610a5'` → the two bound lines byte-identical + sha256 `0a8824ed…`.
- Release (after push): `git ls-remote --tags origin refs/tags/v0.32.18` → BOTH the annotated object and the `^{}` peeled ref; stage receipt; `ls /home/nea/agents-ensemble/releases/ | grep v0.32.18`.

## Bash-raises used

none. Every bash command stayed under the 600 s default (longest: the merged-tree 7-suite gate, ~23 s). The release stage runs under `proc` (background) per the long-operation rule — not a blocking bash call.

## Complexity self-assessment

**medium** (assessed in §2.5, before dispatch). No handover was raised and no override applies. The two fixes were medium: a focused single-function tx-safety fix with a stub-based test suite, and docs synthesis plus one fenced single-row edit. The release-slot collision and the foreign commit were coordination events, not complexity.
