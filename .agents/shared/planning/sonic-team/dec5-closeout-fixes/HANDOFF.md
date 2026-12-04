# HANDOFF — DEC-5 close-out: ens_db pre-image parity + disk-cleanup-fence plan home (v0.32.19; re-dispatch #1)

**Lane:** sonic-developer (standard-path commission + re-dispatch #1) · **Task:** `dec5-closeout-fixes` · **Original base:** `origin/latest d9db17884cb52980af2e072eec854b99a12a7d63` · **Re-dispatch base:** `origin/latest 5f5bbcd8989ba4041c37dd710889930e7011c9ab` (merged as `b03b761d1`, NO rebase, NO history rewrite) · **Integration branch:** `sonic/dec5-closeout-fixes` · **Releases:** `v0.32.18` (original commission; tag peeled `86382d5764e1af33e6abeff55efd14e005108754`) and `v0.32.19` (this re-dispatch; cut `a3977ee260498b5d9fd5d820ed0ae00013fd55ee`)

HANDOFF_PATH = .agents/shared/planning/sonic-team/dec5-closeout-fixes/HANDOFF.md

## Files touched across modules

**Original commission — module fix1-ens-db-returning** (sonic-coder `ae4076d4-f8c3-4840-aa80-07f506855217`, module tip `2d31d86ff`, merge `925facf7a` — slot 1):
- `daemon/tools/ens_db_tools.py`
- `tests/unit/tools/test_ens_db_pre_image_parity.py` (new)

**Original commission — module fix2-disk-cleanup-docs** (sonic-coder `f32ca6d3-3b5a-4a00-b309-4d5685ad9f08`, module tip `d9ca5e85b`, merge `2bee755b9` — slot 2):
- `.agents/shared/planning/disk-cleanup-fence/FINALIZE-RUNBOOK.md` (new), `README.md`, `decisions.md`, `history-check.md`
- (DB-only, no repo file) live row `source_configs.source_id=34464b40-d1c1-42c7-9fee-78fed75610a5`

**Re-dispatch #1 — module fix1-r2** (sonic-coder `ae4076d4-…`, module tip `6bff2e350`, merge `f53911bbf` — slot 1):
- `daemon/tools/ens_db_tools.py` (comment-stripper + own-line LIMIT; docstring corrected)
- `tests/unit/tools/test_ens_db_pre_image_parity.py` (13 → 17 nodes)
- `test/packs/ens_db_pre_image_mutation_sonic_test.sh` (mechanical: `EXPECT_COLLECTED` 17 + M-A anchor re-target)

**Re-dispatch #1 — module fix2-r2** (sonic-coder `f32ca6d3-…`, module tip `cf36e621d`, merge `04472ccd5` — slot 2):
- `.agents/shared/planning/disk-cleanup-fence/FINALIZE-RUNBOOK.md` (as-of-marked census)
- `.agents/shared/planning/disk-cleanup-fence/README.md` (file-table row)
- `.agents/shared/planning/disk-cleanup-fence/evidence/post-flip-message-2026-12-04.txt` (new, committed evidence)

**Tester gate artifacts (landed by this lane):** `.agents/tester/PACKS.md` (row), `.agents/tester/RESULTS/sonic-dec5-closeout-fixes-results.md`, `test/packs/ens_db_pre_image_mutation_sonic_test.sh` — landed `299dcaf4e`; registry row refreshed `ac6e48631`.

**Release cuts (giter `c4e5b02d-c52b-4ffd-a427-cb76a7a5ff24`):** `17ed56060` (v0.32.18) and `a3977ee26` (v0.32.19) — each 7 files: `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`, `daemon/tools/upgrade_tools.py`, `scripts/upgrade/lib.sh`.

**Integration commits (mine):** `925facf7a`, `2bee755b9`, `3a913ccec` (v0.32.18 finalize merge), `299dcaf4e` (artifacts), `b03b761d1` (re-dispatch base merge), `f53911bbf`, `04472ccd5` (r2 merges), `ac6e48631` (registry refresh), plus this handoff commit.

**Foreign content disclosed (not this lane's work):** `31baef832` ("promptver teardown … de-hardcode PG_TEST_PASSWORD", 2 test files) committed onto this integration branch at 2026-12-04T19:40:21Z by an agent identifying as giter that this lane did not dispatch for that change; byte-identical to the parallel lane's shipped `a3dffde7a`. Anomaly `1deb3c9c-a4ac-4e33-979f-492d7993dd88`.

## What changed

**FIX 1 (original) — `ens_db_repair_execute` DML pre-image capture.** (a) PARSE: a trailing `RETURNING` is no longer swallowed into the shadow SELECT's WHERE — before, `\bWHERE\b(.*?)(?:;|$)` with DOTALL ran to end-of-statement, so `UPDATE t SET x=1 WHERE id=2 RETURNING *` built `SELECT * FROM t WHERE id=2 RETURNING * LIMIT 100` (PG rejects RETURNING in a SELECT). (b) TX SAFETY: the shadow SELECT runs inside `session.begin_nested()` (SAVEPOINT) — on failure ROLLBACK TO SAVEPOINT, error logged, OUTER tx usable, helper best-effort `None`; before, the except swallowed it with no rollback and PG left the tx ABORTED → the real UPDATE raised `InFailedSqlTransaction`. (c) STRUCTURAL: the dry-run DML branch calls the SAME helper before the DML and emits an honest `PRE-IMAGE:` line (never silent).

**RE-DISPATCH #1, finding 1 — LIMIT immunity (the only product-code change).** The builder emitted `… WHERE {w} LIMIT {n}` on ONE line, so a WHERE tail carrying a same-line `--` comment (or `/* … */`) swallowed the LIMIT into the comment — the shadow SELECT became UNBOUNDED and `_rows_to_dicts` materialised EVERY matching row before slicing to 100. Now: `_strip_sql_comments()` strips comment text from the captured tail (quote-aware; an UNTERMINATED `/*` truncates the tail at the comment start so it cannot swallow the LIMIT line); tail sanitisation is COMMENT-FIRST then RETURNING; the builder puts the LIMIT on its OWN line in BOTH branches (`SELECT * FROM t WHERE {w}\nLIMIT 100` / `SELECT * FROM t\nLIMIT 100`). The helper docstring no longer promises every mis-detection "degrades to a failed shadow SELECT" — a dollar-quoted mis-detection now yields a BOUNDED-but-different row set (documented); no mis-detection can produce an unbounded scan. Pins: 13 → 17 nodes (4 LIMIT-immunity pins; the 5 existing shadow-SQL-text pins updated to the new shape).

**FIX 2 (original) + re-dispatch findings 3–4 — disk-cleanup-fence plan home.** Plan home verified: added `4bf02c122` (`feature/disk-cleanup-fence`), entered `origin/latest` via merge `7d8161262` (2026-12-02); a fresh reader cannot find it on disk because the canonical checkout is DETACHED at `bf4bfde6e` (predates it), release payloads ship no `.agents/`, and the live install (0.32.15) has no `.agents/shared/planning/disk-cleanup-fence`; the stale local `latest` (`fd4acbaf1`) DOES carry it but is **169 commits behind** (as of `origin/latest 5f5bbcd89`, measured 2026-12-04T22:04:13Z) and checked out by no worktree. `FINALIZE-RUNBOOK.md` names the four undefined procedural steps; dated landed-notes refresh the stale "NO MERGE COMMIT EXISTS YET" claim (naming merge `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4`). Re-dispatch: the §0 census is re-measured with explicit as-of markers (the 169 is COMMIT-SCOPED; the worktree count 57 / 50-carrying is MACHINE state — it drifted 56→57 in 5m16s with NO commit in between, which the runbook records as the proof of that distinction), and the POST-FLIP envelope message **text** is archived as committed evidence: `.agents/shared/planning/disk-cleanup-fence/evidence/post-flip-message-2026-12-04.txt` (body sha256 `0a8824ed06e13d68584f8c44f52764ac9eeb4c17ec12b2c949983a598ecb05e4`, 59450 bytes / 798 body lines, L303 `MERGE_SHA=8406f49474b73a7ae030fd81eb1a0a24aa45e0e4`, L304 `EXPECTED_BLOB_SHA256=01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0`, `UNRESOLVED PLACEHOLDERS` count 0) — the byte-identity claim is now self-evidencing from the tree, with the re-verify command in the runbook §3. The live-row prose flip itself (original commission): spans L52-63/L305-315/L317-325 flipped, L303/L304 byte-identical, single guarded UPDATE rowcount=1, `updated_at` NOT written; integrator re-verified read-only (msg sha256 `0a8824ed…`, unresolved 0, `<PENDING-FINALIZE>` residual 8).

**Gate artifacts.** The tester's mutation pack is IN the tree and registered (`.agents/tester/PACKS.md:6312`); the registry row carries the re-run RESULT on the re-dispatch merged tree `04472ccd5`.

**Release v0.32.19.** bump `0.32.18 → 0.32.19` at four sites + `uv.lock` (`uv lock --check` rc=0); `CHANGELOG.md` `## [v0.32.19] — 2026-12-04`; D6-8 re-pin BOTH `PIPELINE_SCRIPTS_FLOOR_COMMIT` and `PIPELINE_SCRIPTS_REV` to `b03b761d17997f29d84d71cdf0bf06eddc95fa89` (this cut's step-1 merge) — stage-time gates `_pipeline_scripts_stamp_verdict` / `_pipeline_scripts_floor_verdict` / executor-family coverage all ACCEPT.

## What is UNTESTED

- **Real-psycopg PG abort/recovery of the savepoint guard** — modeled by the PG-abort-semantics stub + an empirical SQLite `begin_nested` probe; no disposable PG provisioned, `ENSEMBLE_TEST_PG_URL` never pointed at a live/dev DB.
- **Real PG execution of the new own-line-LIMIT / comment-stripped shadow-SQL shapes** — verified on SQLite only (the shapes are standard, driver-independent SQL, but PG itself was not exercised).
- **The dollar-quoted-string mis-detection path** — documented, deliberately not pinned (no harness support).
- **The envelope's own STEP 1/STEP 2 fence run** — not executed (it would exercise the destructive sweep).
- **The live-row flip's effect on an actual weekly sweep run** — not exercised.
- **The release stage result** — recorded in the final report to sonic-leader, not here (this handoff is committed before the push by design).
- **The Close Gate receipts** — the Close Gate runs AFTER merge → push → stage (`workflow.md` §5.1); its `wt-close:` / `wt-refuse:` lines are in the final report, not here.
- **Knowledge gap:** the plan-open `explore()` timed out (300 s) — no stored-experience distillation rode into the briefs.

## Known risks

- **Module 1:** quote-parity mis-detection on dollar-quoted strings/comments → a BOUNDED-but-different pre-image row set (best-effort contract; documented). `begin_nested` adds one SAVEPOINT round-trip per DML commit/dry-run; drivers without savepoint support degrade capture to `None` with a warning. The `PRE-IMAGE:` line is new agent-visible output. Pre-existing and untouched: a captured tail containing `:name` is still parsed as a SQLAlchemy bind parameter by `text()`.
- **Module 2:** the scheduler chain re-arm does a FULL-REPLACE read-modify-write of `config` — a stale-read race could clobber the prose flip (weekly row, small window). **8 residual `<PENDING-FINALIZE>` command-template slots** — a verbatim run fails CLOSED (safe); the runner must substitute L303/L304. The prior lane's `scope-pre/post.tsv` hashed `config::text` while its column names claimed `config->>'message'` (anomaly `d46acf30`). The worktree census numbers are MACHINE state and drift within minutes — the runbook now says so and tells the reader to re-measure. The archived post-flip message is ~60 KB of operator sweep text in the repo tree (published by explicit instruction); a future re-archive must re-run the credential scan.
- **Release-slot history:** `v0.32.17` was taken by the parallel lane (a PRE-BUMP tree, pyproject 0.32.16; anomaly `4d1d87a3`) — this lane cut `v0.32.18` and then `v0.32.19`; `v0.32.18` is never re-cut. The CHANGELOG steps `v0.32.16 → v0.32.18 → v0.32.19` (the parallel lane's `v0.32.17` has no CHANGELOG entry — not this lane's to author).
- **Foreign commit on this integration branch:** `31baef832` (see Files) — benign (byte-identical to shipped content) but an ownership-boundary violation; anomaly `1deb3c9c`.
- **My own race (found and disproven):** the first merged-tree pack run returned `RESULT: FAIL` because the pack was launched under `proc` concurrently with the merge and read a partially checked-out tree (old pack file + new test file + old module). The clean re-run on the verified-quiescent tree passes; the pack's leg-0 baseline (17 passed) and the module sha256 check are the guard against exactly this. **Rule for the verifier: run the pack only on a quiescent tree.**
- **Module report miscount (original commission):** fix1's report said "17 tests" for a 13-node suite; the re-dispatch suite is genuinely 17 nodes. The 88-passed/4-skipped gate is the authority.

## How to verify

On the merged tree (`/home/nea/ensemble-src-wt-dec5-closeout`; tip = this handoff commit):
- `git log --oneline -14` — expect: this handoff commit, `a3977ee26` (v0.32.19 cut), `ac6e48631` (registry refresh), `04472ccd5`, `f53911bbf`, `cf36e621d`, `6bff2e350`, `b03b761d1`, `299dcaf4e`, `3a913ccec`, `86382d576`, `17ed56060`, `31baef832`, `2bee755b9`, `925facf7a`, `d9db17884` (some beyond 14 lines — use `-20`).
- Import fence: `/home/nea/ensemble-src/.venv/bin/python -c "import daemon.tools.ens_db_tools as m; print(m.__file__)"` → must print THIS worktree's path.
- Gate: `ENSEMBLE_TEST_PG_URL= /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_ens_db_pre_image_parity.py tests/unit/tools/test_ens_db_repair_idempotent.py tests/unit/tools/test_ens_db_tools_select_only.py tests/unit/tools/test_dbpool_txn_hygiene.py tests/unit/tools/test_ens_db_repair_audit.py tests/unit/tools/test_ens_db_repair_killswitch_r13.py tests/unit/tools/test_ens_db_repair_refuses_non_idempotent.py -q` → **88 passed, 4 skipped** (84 at v0.32.18 + the 4 LIMIT-immunity pins).
- Pack: `timeout 600 bash test/packs/ens_db_pre_image_mutation_sonic_test.sh` → `RESULT: PASS` (baseline 17 passed; M-A 9F/8P; M-B 2F/15P; M-C 4F/13P; each restored to 17 passed; worktree module sha256 `c315f6bd46f1565f1cf8ffe555e24f1d342a5670849850164905388ebdf11b4d` unchanged). Run it ONLY on a quiescent tree.
- Version/pins: `grep -n '^version' pyproject.toml` → `0.32.19`; `grep -n 'PIPELINE_SCRIPTS_REV=' scripts/upgrade/lib.sh` and `grep -n 'PIPELINE_SCRIPTS_FLOOR_COMMIT = ' daemon/tools/upgrade_tools.py` → both `b03b761d17997f29d84d71cdf0bf06eddc95fa89`.
- Plan home: `ls .agents/shared/planning/disk-cleanup-fence/` → 5 entries incl. `FINALIZE-RUNBOOK.md` and `evidence/`; `git log --oneline --first-parent origin/latest -- .agents/shared/planning/disk-cleanup-fence/` → **TWO lines**: `2bee755b9` (the fix2 merge) then `7d8161262` (the original entry). After this push the re-dispatch r2 merge `04472ccd5` joins that first-parent path as a third line.
- Evidence artifact (self-evidencing, no DB): `tail -n +44 .agents/shared/planning/disk-cleanup-fence/evidence/post-flip-message-2026-12-04.txt | sha256sum` → `0a8824ed06e13d68584f8c44f52764ac9eeb4c17ec12b2c949983a598ecb05e4`; the runbook §3 carries the fuller re-verify one-liner (body sha + L303 + L304 + unresolved count).
- Live row (read-only; load the live env silently, never print values): `SELECT split_part(config->>'message', E'\n', 303), split_part(config->>'message', E'\n', 304), encode(sha256(convert_to(config->>'message','UTF8')),'hex') FROM source_configs WHERE source_id='34464b40-d1c1-42c7-9fee-78fed75610a5'` → the two bound lines byte-identical + sha256 `0a8824ed…`.
- Release (after push): `git ls-remote --tags origin 'refs/tags/v0.32.19*'` → BOTH the annotated object and the `^{}` peeled ref. **Use the `*` pattern (or a grep) — the bare pattern `refs/tags/v0.32.19` prints only the annotated object and hides the peeled line.** Stage receipt; `ls /home/nea/agents-ensemble/releases/ | grep v0.32.19`.
- Close Gate (after the stage): per-tree G2 CLEAN → G1 MERGED → G3 OURS+UNPROTECTED → G4 UNOCCUPIED; `wt-close:` / `wt-refuse:` receipts in the final report; the two release-stage trees (`ensemble-src-wt-stage-v0.32.18`, `-v0.32.19`) are G3-PROTECTED and are reported as `wt-refuse: guard=G3` — the ceremony lane closes them after promote.

## Bash-raises used

none. All bash commands stayed under the 600 s default (longest: the 7-suite merged-tree gate, ~24 s). The release stage (+ FE build) and the mutation pack ran under `proc` per the long-operation rule — not blocking bash calls.

## Complexity self-assessment

**medium** (the original §2.5 verdict) — unchanged by the re-dispatch: one product-code fix (comment-stripper + own-line LIMIT) closed by the owning coder with 4 new pins, a docs refresh, one evidence archive, and a re-cut release. No handover was raised; no override applies. The release-slot collisions and the foreign commit were coordination events, not complexity.
