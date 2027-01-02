# sonic RESULTS — deep-care-book-chapters-amendment (DESIGN lane verification)

**TEST: PASS** — all nine legs (T1..T9) GREEN on an independent re-derivation; the T5
sensitivity mutants all go RED as required; no fence breached (no live-DB write, no
migration run, no flag armed, no stage/promote/push).

- **Tip:** `f650c6eef9e1d8a4b5ec1e4038d5c6123032cf56` (= `origin/feature/deep-care-book-chapters-amendment`)
- **Base:** `19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb` — 9 commits, 8 changed files, ALL under `.agents/shared/planning/`
- **Surface materialized:** `git -C /home/nea/ensemble-src worktree add --detach /home/nea/ensemble-src-wt-test f650c6ee…` (CLOSED at end of run, receipt below)

## Per-test results

### T1 — DDL APPLIES — PASS
Applied the fragment's UP block (runner semantics: strip full-line `--` comments, split on `;`)
to a temp SQLite under `/tmp` (mktemp dir, discarded on exit; never the live DB).
`PRAGMA table_info(deep_care_chapters)` → exactly, in order:
`id TEXT NOT NULL PK`, `name TEXT NOT NULL`, `begin_version TEXT NOT NULL`, `end_version TEXT NULL`,
`opened_at TEXT NOT NULL`, `opened_by TEXT NOT NULL`, `closed_at TEXT NULL`, `closed_by TEXT NULL`.
Indexes `idx_deep_care_chapters_name`, `idx_deep_care_chapters_opened_at`,
`idx_deep_care_chapters_begin_version` all exist, non-unique, `tbl_name=deep_care_chapters`.

### T2 — IDEMPOTENCY — PASS
UP applied a SECOND time to the same DB: no exception; schema digest unchanged.
- **My digest** (sorted sqlite_master rows, `\x1f`-joined fields, sha256):
  `1de6fe838c86d128a505e176def014d270054df80625727531d0a68586116424`
  produced by `python3 -c` harness `digests(conn)` over
  `SELECT type,name,tbl_name,sql FROM sqlite_master` (sorted-row canon), after seeding the
  unrelated table and applying UP once, then re-applying UP.
- **The lane's recorded digest REPRODUCES** under the lane's own canonicalization
  (`json.dumps(rows from ORDER BY type,name, sort_keys=True, default=str)` → sha256):
  `2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f` — recomputed = recorded. The lane's proof is honest.

### T3 — POSITIVE CONTROL — PASS
INSERT `('ch-001','Chapter One','0.33.20',NULL,'2027-01-02T14:20:00.000000+00:00','human-principal',NULL,NULL)`
round-trips exactly. Close transition `UPDATE … SET end_version='0.33.21', closed_at=…, closed_by=…`
expressible with the other five columns intact. DOWN block removes the table AND all 3 indexes
(zero `deep_care*` objects remain in sqlite_master); the seeded unrelated table (`unrelated`,
row `('u1','keep-me')`) is untouched; only seed objects remain.

### T4 — SEMICOLON HYGIENE (RUNTIME-SPLITTER RULE) — PASS
Command: string-aware scanner (finds `--` outside single-quoted literals, full-line OR inline,
asserts no `;` inside the comment portion) over all 72 fragment lines.
Output: `0 offending comment portions`. Mutant M1 (below) proves the scanner has teeth and that
the corruption is real: with an inline `;` in a comment the splitter yields **5 statements
instead of 4** and apply raises `OperationalError('near "keep": syntax error')`.

### T5 — SENSITIVITY (harness can FAIL) — PASS (all mutants RED, exit 1)
- **M1** `…(name); -- legacy note; keep` → RED: `T4.no-semicolon-in-any-comment-portion` flags line 63;
  runtime corruption confirmed (`near "keep": syntax error`, only 1 of 3 indexes created).
- **M2** all `IF NOT EXISTS` stripped → RED: `T2.second-apply-no-exception` ::
  `OperationalError('table deep_care_chapters already exists')`.
- **M3** `begin_version VARCHAR(64)` → RED: `T1.columns-exact-order-type-notnull-pk`
  (`('begin_version','VARCHAR(64)',1,0)` vs expected `('begin_version','TEXT',1,0)`).

### T6 — BYTE-IDENTITY §2.2a ⇔ fragment UP — PASS
Extraction: §2.2a's fenced ```sql block vs the fragment's UP-CONTRIBUTION block (blank-trimmed).
- doc block sha256:  `c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4`
- fragment block sha256: `c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4`
Equal to each other and to the lane's claimed digest — claim verified independently.

### T7 — BOARD-NOTE READ-BACK (LIVE DB, READ-ONLY SELECT ONLY) — PASS
Dispatch's verbatim query run against `10.44.0.2 ensemble_prod` (credential read once from
`/home/nea/agents-ensemble/.env` into `PGPASSWORD`, never printed; only SELECTs issued):
- `5182 | wi-1ac6692c | ts 2027-01-02T13:46:33.014990+00:00 | 2a9b10e8-140a-4f36-b636-2ed7ad2b4438
  | \x9fe7982b912f39c5bcfde7d32e105d376e47b34d66cc6c4e62c6226795154639`
- `5183 | wi-9815d663 | ts 2027-01-02T13:46:33.014990+00:00 | 2a9b10e8-140a-4f36-b636-2ed7ad2b4438
  | \xe44707f4d51fd35700d6544ba43a802256c5181d7f6a05d286bb688cba0ed984`
DB digests EQUAL the sha256 of the on-disk note bodies (`sha256sum` on the worktree files):
note_wi-1ac6692c.md → `9fe7982b…54639` (3799 bytes, 3775 chars), note_wi-9815d663.md →
`e44707f4…d984` (1977 bytes, 1969 chars). Both match the readback_receipt.
`board_items` NOT mutated: both rows `status='todo'`; `updated_at` exactly
`wi-1ac6692c = 2027-01-02T13:05:13.115139+00:00`, `wi-9815d663 = 2027-01-01T03:11:45.721144+00:00`
(string equality on the TEXT columns — the dispatch's expected values hold verbatim).
Per-card note counts: wi-1ac6692c → 1 (0→1), wi-9815d663 → 13 (12→13), matching the handoff.

### T8 — THE DIFF IS DOC-ONLY — PASS
`git diff --name-only 19b4d7c6d..f650c6ee` → exactly 8 files, ALL under `.agents/shared/planning/`;
grep for `^(daemon/|tests/|test/|frontend/|scripts/|agents/|docs/|config\.yaml)` → NO output
(exit 1 = no match). Nothing outside `.agents/shared/planning/` either. The design fence held.

### T9 — HANDOFF SHAPE — PASS
`grep '^## '` on the handoff yields exactly the seven sections in order:
Files touched across modules · What changed · What is UNTESTED · Known risks · How to verify ·
Bash-raises used · Complexity self-assessment.

## Packs run
- `test/packs/deep_care_chapters_ddl_spec_pack.sh` (NEW this lane, registered in
  `.agents/tester/PACKS.md`, tagged sonic) — **PACK: GREEN**, exit 0 under `timeout 300`.
  Covers T1/T2/T3/T4/T5/T6/T8/T9 (T7 is the opt-in live leg, verified in this report).

## NOT-VERIFIABLE (volunteered)
- The PostgreSQL path: the `.sql` runner is a SQLite NO-OP on PG — no PG DDL was or could be proven
  (matches the handoff's own UNTESTED #3).
- The SQLModel class, `daemon/routers/deep_care.py`, the scope-manifest entry, the book's single
  migration file, and the 24 §4a test functions do not exist at this tip — nothing to test.
- The 3-site index lockstep is specified, not provable until the model class exists.
- The live board VIEW rendering through HTTP was not exercised (the lane's UNTESTED #7 stands);
  only byte-length vs the 4 KiB cap was corroborated (3799 / 1977 < 4096).
- The lane's cited file:line spots (scopes.py, settings.py, test_router_scope_manifest.py) were
  spot-checked via the handoff only; not every citation line was re-opened this run.

## Notes / discrepancies found (do not change the verdict)
- HANDOFF.md "How to verify" §4 says `wi-1ac6692c updated_at 2026-01-02T13:05:13.115139+00:00` —
  the year is a TYPO: the live DB carries `2027-01-02T13:05:13.115139+00:00` (dispatch's value).
  Doc-only lane, so this is a report note, not a red.
- ddl_proof.md's script computes `overall` but never prints it (the six component booleans are
  printed) — cosmetic; the digest reproduces, so the proof itself is sound.
- The proof's positive-control sample uses the v-PREFIXED tag shape (`v0.33.9`) vs the unprefixed
  running-version shape the server stamps — already self-declared as Known risk #3; my harness used
  the unprefixed shape (`0.33.20`).

## Worktree receipt
- Created: `git -C /home/nea/ensemble-src worktree add --detach /home/nea/ensemble-src-wt-test f650c6eef9e1d8a4b5ec1e4038d5c6123032cf56`
- Closed: `git -C /home/nea/ensemble-src worktree remove /home/nea/ensemble-src-wt-test` — after
  removal `git worktree list --porcelain` no longer lists `/home/nea/ensemble-src-wt-test` and the
  path is gone from disk.
