# HANDOFF — DEEP CARE BOOK: THE CHAPTERS AMENDMENT (REVISION 2 — the fix attempt)

**Lane:** sonic-developer · **Branch:** `feature/deep-care-book-chapters-amendment`
**Base of this revision:** `f650c6eef9e1d8a4b5ec1e4038d5c6123032cf56` (the pre-fix tip, pushed)
**Base of the commission:** `19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb` (= `origin/latest` at commission time)
**Commission:** the Emperor's ask of 2027-01-02 — board card `wi-1ac6692c`, priority 5, status `todo`
**Amends:** the ratified Deep Care Book plan — board note id `4653` on board item `wi-9815d663` (2026-12-31, 716 lines)
**Lane type:** DESIGN + SCHEMA AMENDMENT. **NO runtime code. NO release. NO stage. NO migration. NO flag armed. NO trunk write.**

This revision exists because the review leg returned `REVIEW: NEEDS-REVISION`. Every finding F1–F8 is
dispositioned below with its file:line. The review's own "VERIFIED CORRECT" list (coverage, DDL house
style, the §6(j) honesty, the §7 arithmetic, the cage claim, the taxonomy, the live-DB facts, the
board-note hash proof) was not re-litigated.

## Files touched across modules

**Revision 1 (the original four modules)** — the file sets were DISJOINT; all four merges were
conflict-free `--no-ff` merges.
- `chapters-ddl` (`0affaced9`): `chapters_ddl.fragment.sql`, `evidence/ddl_proof.md`
- `chapters-measure` (`6e9f2d55`): `evidence/site_measurements.md`
- `chapters-amendment` (`42434de1`): `CHAPTERS-AMENDMENT.md`
- `chapters-boardnotes` (`fbf28cb4`): `evidence/board_notes/note_wi-1ac6692c.md`, `note_wi-9815d663.md`, `readback_receipt.md`

**Revision 2 (the four fix modules)** — disjoint again.
- `fix-amend` (`1cddc6ce`): `CHAPTERS-AMENDMENT.md` (MODIFIED — 574 lines, +79/−26)
- `fix-frag` (`05bb796c`): `chapters_ddl.fragment.sql` (MODIFIED — 86 lines), `evidence/ddl_proof.md` (MODIFIED — 491 lines)
- `fix-evid` (`83dad166`): `evidence/tester/deep_care_chapters_ddl_spec_pack.sh`, `evidence/tester/sonic-deep-care-book-chapters-amendment-results.md`, `evidence/tester/README.md` (all NEW)
- `fix-note3` (`c9b87093c`): `evidence/board_notes/note2_wi-1ac6692c.md`, `evidence/board_notes/readback_receipt_note3.md` (NEW), `evidence/board_notes/readback_receipt.md` (MODIFIED — one clause corrected)

**Union: 13 files, ALL under `.agents/shared/planning/`.** Verified on the merged tree: zero paths
under `daemon/`, `tests/`, `test/`, `frontend/`, `agents/`, `docs/`, `scripts/`, or
`daemon/migrations/versions/` were created or modified.

## What changed

**The design itself did not change.** The amendment still specifies ONE new table
`deep_care_chapters` inside the book's SINGLE migration file (no new migration, no new model file),
one operator-authenticated REST write path behind a proposed new scope `deep_care:write`, and one
additive read filter. The fence still has three layers plus the inherited per-router scope-cage
requirement. The card's literal column list is still honoured with exactly ONE authorized widening
(`closed_by`). What changed is that six claims were made TRUE.

- **F1 (§3.8, §4a, §8a.4) — the change-span contradiction is gone.** The read response DOES carry a
  `change_span` member — the two anchors plus a DERIVED pointer naming the CHANGELOG section range
  and the git tag range — and the book does NOT assemble the list. The member's shape is defined
  ONCE (`CHAPTERS-AMENDMENT.md:288-299`). The self-contradicting leg is replaced by
  `test_the_read_response_carries_the_change_span_anchors_and_pointer_and_assembles_no_list`
  (`:392`), whose positive control IS the anchors+pointer. §8a item 4 (`:524-528`) is now a
  decision of record, not an open "should ALSO expose".
- **F2 (§3.7, §4a, §6a) — the property is scoped, and the false claim is withdrawn.** It now reads
  "NO PATH IN THE deep_care TOOL SURFACE — the category, its tools, its service — WRITES A CHAPTER
  ROW" (`:105`). The claim that the chapter table is "not reachable from `daemon/tools/` at all" is
  gone (grep → 0). A new subsection (`:116-130`) names the house-wide baseline this amendment does
  NOT change: `ens_db_repair_execute` (`daemon/tools/ens_db_tools.py:939`, docstring `:946`) writes to
  the daemon's own `ensemble_prod`, its classifier routes a bare INSERT to DML (`:283`, `:286-287`,
  `:293`), the R14 gate refuses only uuid/random/now()/nextval (`:229-239`, `:435-443`), it is
  disabled by its own operator switch by default, is nonce-gated and is `repair_log`-audited,
  `ens-db` is held by exactly one seat (`agents/maintenancer/meta.json`), and 45 of 64
  `agents/*/meta.json` also allow `bash`. The import-graph-only leg is replaced by
  `test_no_path_in_the_deep_care_tool_surface_writes_a_chapter_row` (`:360`). New risk §6a(l) (`:446`).
- **F3 (§4a, §8a) — criterion (2) is falsifiable, in two halves, with a named owner.** The book half
  is `test_read_by_chapter_returns_the_book_span_and_excludes_rows_outside_the_window` (`:348`): it
  plants three rows (before / inside / after the window) and asserts the out-of-window row is ABSENT,
  so it can fail. The anchor leg is TIGHTENED to require resolvability (`:349`), kept separate from the
  window leg. The change-list half names **THE RELEASE LANE** as owner and the surface it owns (the
  house's per-version `CHANGELOG.md` range plus the git tag range) (`:350`), and the work is a NAMED
  follow-up commission at §8a item 11 (`:559-563`).
- **F4 — a third board note corrects the durable record.** `board_notes` id **5197** on
  `wi-1ac6692c` carries the journal correction (the LIVE install's release journal at
  `/home/nea/agents-ensemble/releases/state.json` is authoritative — `current=v0.33.17`,
  `previous=v0.33.16`, 175 entries; the SOURCE-CHECKOUT copy at
  `/home/nea/ensemble-src/releases/state.json` is the stale one) and the criterion-(2) split, so the
  Emperor sees which half the book answers. Notes 5182 and 5183 are append-only and were NOT touched.
- **F5 (§:254)** — the newest changelog entry at the pinned tip is `## [v0.33.20]` at
  `CHANGELOG.md:9`; `## [v0.33.19]` IS at `:24`.
- **F6 (this file, §"How to verify" step 4)** — the year is **2027**-01-02, not 2026.
- **F7 (§:114)** — the count convention is consistent: "14 paths (13 modules + `__init__.py`)" and
  "57 paths (56 modules + `__init__.py`)".
- **F8 (the fragment)** — the fragment now says EXACTLY where each half lands. The half-markers are
  BARE (`-- ==== UP-CONTRIBUTION ====`, `-- ==== DOWN-CONTRIBUTION ====`) and the placement prose plus
  the CARRY WARNING live in the header — because the house harness builds `frag_block` from `up_part`
  WITHOUT comment-stripping, so prose trailing a marker substring is glued onto the first `CREATE`.
  See "Known risks" #11 for the two amendment rounds this took.
- **A6** — the house DDL-spec harness and its RESULTS are now DURABLE on the branch
  (`evidence/tester/`), byte-identical to the tester's artifact.
- **A7** — the `PACKS.md` registry row is recorded as an OPEN ITEM owned by the implementation lane
  (§8a item 12, `:566`).

## What is UNTESTED

**This is a DESIGN lane. Nothing was executed against any runtime.** Read this before judging it.

1. **No runtime code exists, so no runtime behaviour was tested.** No daemon code, route, service,
   model class, test file or migration file was written. The §4a test functions are SPECIFIED, not
   written and not run.
2. **The DDL fragment was proven ALONE on a temp SQLite, not inside the book's migration file.** That
   file does not exist yet.
3. **The PostgreSQL path is UNPROVEN.** The runner is a no-op on PostgreSQL, so the `.sql` alone
   creates nothing live. No PostgreSQL DDL was executed.
4. **The 3-site index lockstep is SPECIFIED, NOT PROVEN.** The model class does not exist; the three
   index names in the fragment are the contract its `__table_args__` must match byte-for-byte.
5. **The scope cage's failure mode was READ, not PROVOKED.** No mount was made; `/api/deep-care` is
   still absent from the pinned manifest.
6. **The operator route's three fence layers are SPECIFIED, NOT IMPLEMENTED** — including the
   fail-closed-under-auth-OFF recommendation, which is a proposal awaiting a ruling (§8a.3).
7. **The board notes' VIEW rendering was not exercised over HTTP.** The 4 KiB render cap was checked
   ARITHMETICALLY against the measured byte lengths (3799, 1977 and 3963 bytes).
8. **The LOC and size estimates in §7a are reasoned ranges, not measured.**
9. **§6a(h) — that a chapter opened mid-cut may match no git tag — is a reasoned projection** from
   the measured version-shape split, not an observed failure.
10. **The change span is assembled NOWHERE.** The book stores the anchors; no code produces a
    between-versions change list. The `change_span` member is SPECIFIED, not implemented.
11. **The migration version prefix is NOT fixed** — the implementation lane picks it at cut time.
12. **The ens-db figures are from `git show`/`git grep` against the pinned SHA, not from a live
    invocation of the tool.**

**What WAS executed, and verified:** the house DDL-spec harness's own legs, against a temp SQLite
under `/tmp` — the fragment parses to the expected four UP and four DOWN statements, the UP block is
byte-identical to the amendment's §2.2a block (`c34c6ffa…`), the twice-apply is a no-op, the positive
control round-trips, the DOWN drops the table and its indexes, the comment hygiene holds, and a
seeded unrelated table is untouched. The schema digest is unchanged at `2966dd53…`. The DDL proof
reproduces FROM THE MERGED TREE. The three board notes' committed blobs hash to the database's own
`sha256(convert_to(text,'UTF8'))`.

## Known risks

1. **Board note `5182` carries an IMPRECISE parenthetical and it is PERMANENT.** It says "the release
   journal is measured stale on this host". The live install's journal is authoritative; the SOURCE
   CHECKOUT's copy is the stale one. `board_notes` is append-only, so this cannot be edited — the
   correction of record is note **5197**. Both cards' `updated_at`, `status` and `title` are unchanged.
2. **The release journal exists in TWO copies with DIFFERENT FRESHNESS.** A reader who consults
   `/home/nea/ensemble-src/releases/state.json` gets null pointers and a WRONG answer; the authority
   is `/home/nea/agents-ensemble/releases/state.json`. Path selection is the hazard.
3. **The DDL proof's positive-control sample value uses the v-PREFIXED tag form** (`v0.33.9`) while
   the value the server stamps is the UNPREFIXED running version (`daemon/__init__.py` is
   `"0.33.20"`, the house's `binary_version` shape). Cosmetic — the column is TEXT either way.
4. **The plan's own line numbers are stale in at least five places.** The amendment says so at each
   site it touches; a reviewer may find others it did not touch.
5. **The slot label is contested.** The plan's §7 says `v0.33.7`; the card's dated correction-of-record
   notes carry the cut to `v0.33.10`. Note `5182` states both, because card titles are create-only.
6. **The fail-closed-under-auth-OFF recommendation DIVERGES** from the house's default scope-gate
   inertness. It is flagged for a ruling (§8a.3), not smuggled in.
7. **The §8a.3 recommendation to expose a derived CHANGELOG/git pointer is a design choice.** The
   front door may prefer the book to expose no pointer at all.
8. **The route mount adds to two pinned census assertions** (mounts 43→44, declared routes 129→130) —
   a same-commit obligation and the easiest one to miss.
9. **The doc↔fragment DDL seam is VERIFIED, NOT ENFORCED.** They are byte-identical at merge
   (`c34c6ffa…`); nothing in the tree keeps them that way. Any future edit to one side must re-verify
   the other.
10. **The house pack's T8 COUNT leg is pinned to the pre-fix 8 and now measures 13.** Measured on the
    merged tree: `FILES = 13`, `BAD = []` (no runtime paths), `OUTSIDE = []` (everything under
    `.agents/shared/planning/`); over the REVISION range (pre-fix tip -> final tip) `FILES = 10` with
    the same two empty guards. The pack asserts `[ "$FILES" -eq 8 ]`, so its T8 reads RED on the stale
    COUNT while BOTH of the properties it guards still hold, and the pack's summary line prints
    `PACK: RED` even though `DDL-HARNESS OVERALL: GREEN` - every T1..T6 leg PASSES and all three T5
    mutants go RED. No legitimate base satisfies its pinned 8, so the count leg is simply stale. The +5 is this revision: the third
    note, its receipt, and the three durable tester files — all inside `.agents/shared/planning/`. The
    pack belongs to the tester; re-pinning its count is the tester's or the implementation lane's move.
11. **THE FRAGMENT'S MARKERS ARE A CONTRACT WITH THE HOUSE HARNESS, AND IT TOOK TWO ROUNDS TO GET
    RIGHT.** The harness hardcodes `UPM`/`DNM` at its line 61 and slices the fragment at
    `text.index(UPM)+len(UPM)`, so a marker RENAME silently breaks the parse, and prose on the marker
    LINE glues itself onto the first `CREATE`. The first rename broke the harness; the first
    correction (old substring + trailing prose on the marker line) broke it again, because the
    harness builds `frag_block` from `up_part` without comment-stripping. The constraint is now
    PROVEN and PINNED by proof checks (iii) and (iv): both marker lines bare, no comment line between
    them, and the pack's exact logic asserted in the proof. Anyone renaming the markers again must
    re-run that proof — the harness will not tell them, it will just fail.
12. **Two figure corrections were made against the lane's own earlier brief** and are now in the
    record: the undecorated-route count is 135 undecorated / 67 write-method (not "roughly a
    hundred"), and the release-journal premise applies to the source-checkout copy (not the live one).
13. **A trigger census in the shipped `readback_receipt.md` was WRONG and is now corrected.** It
    claimed `pg_trigger` returns zero rows; the measured census is 2 INTERNAL FK-constraint triggers
    (`RI_ConstraintTrigger_c_957880`, `RI_ConstraintTrigger_c_957881`, `tgisinternal = true`,
    non-mutating) and 0 USER triggers. The no-side-effect conclusion rests on the unchanged
    `board_items` evidence, not on the census.
14. **Out-of-brief writes, disclosed:** the `fix-amend` module recorded one POK operating fact
    (`ens-db-02-bare-insert-passes-r14-gate`) outside the file list it was given. The fact is real and
    measured, and it is flagged here rather than silently absorbed. The shared checkout
    `/home/nea/ensemble-src` (258 uncommitted files from other lanes) and `.agents/tester/PACKS.md`
    were NEVER written by this lane.

## How to verify

Run on the MERGED tree.

```
# 1. the design-lane fence: only .agents/shared/planning/ changed
git diff --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb..HEAD | grep -v '^\.agents/shared/planning/'   # expect NO output
git diff --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb..HEAD | grep -E '^(daemon/|tests/|test/|frontend/|scripts/|agents/|docs/)'   # expect NO output
git diff --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb..HEAD | wc -l    # expect 13 (the pack's T8 expects 8 - see Known risks #10)

# 2. the doc/fragment DDL seam is byte-identical
awk '/^CREATE TABLE IF NOT EXISTS deep_care_chapters/{f=1} f{print} /^CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_begin_version/{if(f)exit}' \
  .agents/shared/planning/deep-care-book/CHAPTERS-AMENDMENT.md > /tmp/a.txt
grep -vE '^\s*--' .agents/shared/planning/deep-care-book/chapters_ddl.fragment.sql \
  | sed -n '/CREATE TABLE/,/idx_deep_care_chapters_begin_version/p' > /tmp/b.txt
diff /tmp/a.txt /tmp/b.txt && sha256sum /tmp/b.txt   # expect: no diff, c34c6ffa3d4bf700...

# 3. THE HOUSE'S OWN HARNESS, end to end (this is the DDL-spec gate)
timeout 300 bash .agents/shared/planning/deep-care-book/evidence/tester/deep_care_chapters_ddl_spec_pack.sh <THIS_TIP> 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb
# expect, MEASURED on this tip: "DDL-HARNESS OVERALL: GREEN" with the summary line "PACK: RED" and
#         "T8=1 T9=0 harness=0" - the ONE red leg is T8's stale file count (files=13, bad=[],
#         outside=[]): BOTH properties it guards still hold. T1..T6 all PASS (incl. T6 doc==frag==
#         c34c6ffa...) and all three T5 mutants go RED. T8 also fails over the REVISION range
#         (files=10) - no legitimate base satisfies its pinned 8, so the count leg is simply stale.

# 4. the DDL proof reproduces from the merged tree (temp SQLite under /tmp; never the live DB)
sed -n "/python3 - <<'PY'/,/^PY$/p" .agents/shared/planning/deep-care-book/evidence/ddl_proof.md \
  | sed '1d;$d' > /tmp/proof.py && python3 /tmp/proof.py
# expect: all checks PASS; schema digest 2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f

# 5. the three board notes are live, and the cards were never edited
export PGPASSWORD=$(grep '^POSTGRES_PASSWORD=' /home/nea/agents-ensemble/.env | cut -d= -f2)
psql -h 10.44.0.2 -p 5432 -U ensemble -d ensemble_prod -Atc \
  "select id, item_id, ts, author_instance, length(text), encode(sha256(convert_to(text,'UTF8')),'hex') from board_notes where id in (5182,5183,5197) order by id;"
psql -h 10.44.0.2 -p 5432 -U ensemble -d ensemble_prod -Atc \
  "select id, updated_at, status from board_items where id in ('wi-1ac6692c','wi-9815d663') order by id;"
# expect: ids 5182/5183/5197 with the sha256 values recorded in evidence/board_notes/readback_receipt.md
#         and readback_receipt_note3.md
# expect: wi-1ac6692c updated_at 2027-01-02T13:05:13.115139+00:00, wi-9815d663 updated_at 2027-01-01T03:11:45.721144+00:00,
#         both status todo (the year is 2027, not 2026 - this line was corrected in this revision)

# 6. the fragment's marker contract still holds against the house harness
python3 -c "
import re; t=open('.agents/shared/planning/deep-care-book/chapters_ddl.fragment.sql').read()
print('runner regex UP  :', re.search(r'--\s*UP\s*\n', t))
print('runner regex DOWN:', re.search(r'--\s*DOWN\s*\n', t))
print('pack UPM present :', '-- ==== UP-CONTRIBUTION ====' in t)
print('pack DNM present :', '-- ==== DOWN-CONTRIBUTION ====' in t)"
# expect: None, None, True, True
```

**What a verifier CANNOT verify from this tree** (because it does not exist yet): the SQLModel model
class, the operator route, the scope-manifest entry, the book's single migration file, and any of the
§4a test functions.

## Bash-raises used

**none.** Every command in both revisions — the eight module briefs, the eight merges, the
independent proof re-runs, the harness end-to-end run and the live read-back checks — ran under the
default 600 s per-command cap. No raise was requested from sonic-leader and none was consumed. No
background `proc` was required.

## Complexity self-assessment

**`medium`** — the verdict made BEFORE any module was dispatched in revision 1, carried forward
unchanged into revision 2, and NOT softened. No override was applied.

Why `medium` and not `low`: the commission carries live-database writes (three append-only
`board_notes` INSERTs with sha256 read-back proof), a genuine front-door authorization decision (a
new scope in a CLOSED v1 taxonomy), a cross-artifact consistency requirement (the DDL in §2.2a and
the machine-readable fragment must not drift), and a cross-module contract with a harness this lane
does not own (the fragment's markers).

Why `medium` and not `high`: there is NO runtime code, NO migration file, NO release, NO stage and
NO trunk write; the commission decomposes into modules with DISJOINT file sets, all of which merged
without a single conflict.

What made it `medium` rather than `low` is recorded above rather than buried: the fence's depth
depends on a scope decision nobody has ratified, the change span's home is contested, the release
journal's path hazard is a live trap for the next reader, and the fragment's marker strings are a
silent contract with the house's harness.
