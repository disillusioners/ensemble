# HANDOFF — DEEP CARE BOOK: THE CHAPTERS AMENDMENT

**Lane:** sonic-developer · **Branch:** `feature/deep-care-book-chapters-amendment`
**Base:** `19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb` (= `origin/latest` at commission time)
**Module-merge tip:** `433585da6` (this HANDOFF is the commit that follows it)
**Commission:** the Emperor's ask of 2027-01-02 — board card `wi-1ac6692c`, priority 5, status `todo`
**Amends:** the ratified Deep Care Book plan — board note id `4653` on board item `wi-9815d663` (written 2026-12-31, 716 lines)
**Lane type:** DESIGN + SCHEMA AMENDMENT. **NO runtime code. NO release. NO stage. NO migration run. NO flag armed. NO trunk write.**

## Files touched across modules

Per-module grouping preserved. The four module file sets were DISJOINT, and all four merges were
conflict-free `--no-ff` merges — the partition did its job.

**Module `chapters-ddl`** (branch `feature/dcb-ch-ddl`, tip `0affaced9`)
- `.agents/shared/planning/deep-care-book/chapters_ddl.fragment.sql` (72 lines)
- `.agents/shared/planning/deep-care-book/evidence/ddl_proof.md` (283 lines)

**Module `chapters-measure`** (branch `feature/dcb-ch-measure`, tip `6e9f2d55`)
- `.agents/shared/planning/deep-care-book/evidence/site_measurements.md` (714 lines, 29 items)

**Module `chapters-amendment`** (branch `feature/dcb-ch-amendment`, tip `42434de1`)
- `.agents/shared/planning/deep-care-book/CHAPTERS-AMENDMENT.md` (521 lines)

**Module `chapters-boardnotes`** (branch `feature/dcb-ch-boardnotes`, tip `fbf28cb4`)
- `.agents/shared/planning/deep-care-book/evidence/board_notes/note_wi-1ac6692c.md` (3799 bytes)
- `.agents/shared/planning/deep-care-book/evidence/board_notes/note_wi-9815d663.md` (1977 bytes)
- `.agents/shared/planning/deep-care-book/evidence/board_notes/readback_receipt.md` (70 lines)

**Module `sonic-developer`** (this file)
- `.agents/shared/planning/sonic-team/deep-care-book-chapters-amendment/HANDOFF.md`

**Union:** 8 files, ALL under `.agents/shared/planning/`. Zero paths under `daemon/`, `tests/`, `test/`,
`frontend/`, `agents/`, `docs/`, `scripts/`, or `daemon/migrations/versions/` were created or modified
(verified on the merged tree).

## What changed

One new table, `deep_care_chapters`, specified as a DDL SPEC FRAGMENT that joins the Deep Care Book's
SINGLE migration file — so the chapter table exists from the book's FIRST table and is never
retrofitted by a later migration. Eight columns: `id`, `name`, `begin_version`, `end_version`,
`opened_at`, `opened_by`, `closed_at`, `closed_by`. Three indexes, names byte-identical to the
SQLModel `__table_args__` the implementation lane must write. A chapter is OPEN exactly when
`end_version IS NULL`, so there is no status column. The only permitted mutation is insert-once at
open and update-once at close, and the close writes only `end_version`, `closed_at`, `closed_by`.

The fence has three layers and one inherited house constraint:
1. **NO AGENT TOOL.** No verb of `deep_care_write` may create or close a chapter; the plan's §3.3 op
   enum stays exactly its four verbs; the plan's §3.6 tool-registry sites do not change at all.
2. **OPERATOR ROUTE ONLY.** The only write path is `POST /api/deep-care/chapters` and
   `POST /api/deep-care/chapters/{id}/close` in a new `daemon/routers/deep_care.py`, gated by
   `scope_required("deep_care:write")` — a PROPOSED new scope, still a front-door decision.
3. **HUMAN ACTOR + SERVER STAMP.** `opened_by` / `closed_by` carry the authenticated principal
   (`AuthContext.subject`); `begin_version` / `end_version` carry the server's running release
   version; `opened_at` / `closed_at` carry the server clock. A client can supply none of them.
4. **INHERITED SCOPE CAGE.** The house pins a per-router scope manifest inside a test file; families
   absent from it FAIL the cage. `/api/deep-care` is absent today, so the implementation lane must
   add the entry in the SAME commit as the mount — and the entry must be the explicit scope, never
   the wildcard.

The query splits honestly into two halves. The **book span** (the book's own entries inside
`[opened_at, closed_at]`) IS the book's scope and needs no new column on `deep_care_entries`. The
**change span** (the work between the two versions) is NOT the book's scope: the book stores the two
version ANCHORS, and the change list is the release lane's changelog plus git. An agent may READ a
chapter and answer the Emperor's question; it may never create or close one.

Also changed: two append-only board notes were INSERTED into the live board (ids `5182` on
`wi-1ac6692c` and `5183` on `wi-9815d663`), recording the design and the amendment-of-record without
editing a single card title, body, status or tag.

## What is UNTESTED

**This is a DESIGN lane. Nothing was executed against any runtime. Read this section before judging
the design.**

1. **No runtime code exists, so no runtime behaviour was tested.** No daemon code, no route, no
   service, no model class, no test file, no migration file was written. The 24 named test functions
   in the amendment's §4a are SPECIFIED, not written and not run.
2. **The DDL fragment was proven ALONE, not inside the book's migration file.** The proof applies the
   fragment to a temp SQLite twice (second run a no-op), round-trips a row, drops it, and proves an
   unrelated table is untouched. It does NOT prove the fragment in the context of the book's single
   migration file — that file does not exist yet.
3. **The PostgreSQL path is UNPROVEN.** The live tables would come from `create_all` plus the late
   model import, not from the `.sql`. The runner is a no-op on PostgreSQL, so the `.sql` alone
   creates nothing live. No PostgreSQL DDL was executed.
4. **The 3-site index lockstep is SPECIFIED, NOT PROVEN.** The model class does not exist. The three
   index names in the fragment are the contract the model's `__table_args__` must match
   byte-for-byte, and the parity test does not exist yet.
5. **The scope cage's failure mode was READ, not PROVOKED.** No mount was made and no violation
   provoked. The `/api/deep-care` family entry does not exist.
6. **The operator route's three fence layers are SPECIFIED, NOT IMPLEMENTED.** In particular the
   recommendation that the route FAIL CLOSED under auth-OFF is a proposal awaiting a ruling, and it
   diverges from the house's default scope-gate inertness.
7. **The board notes' VIEW rendering was not exercised through HTTP.** The 4 KiB render cap was
   checked ARITHMETICALLY against the measured byte length (3799 and 1977), not by loading the view.
8. **The LOC and size estimates in §7a are reasoned ranges, not measured.**
9. **The §6a(h) claim that a chapter opened mid-cut may match no git tag is a reasoned projection**
   from the measured version-shape split, not an observed failure.
10. **The change span is assembled NOWHERE.** The book stores anchors only; no code in this lane (or
    any lane) produces a between-versions change list.
11. **The migration version prefix is NOT fixed.** The implementation lane picks it at cut time; it
    must be lexicographically after the then-current maximum (measured at the pinned tip:
    `20270102_120000_add_board_quick_ref_columns.sql`).

**What WAS verified, by me, on the merged tree:**
- The DDL in the amendment's §2.2a and the fragment's UP block are **byte-identical** — sha256
  `c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4` on both sides, empty diff.
- The DDL proof **reproduces from the merged tree** — schema digest
  `2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f`, all checks PASS.
- The committed note blobs **re-hash to the database's** `sha256(convert_to(text,'UTF8'))` — EQUAL for
  both notes.
- `board_items` is **provably untouched** — both `updated_at` values unchanged, both `status` still
  `todo`, titles intact, no trigger on `board_notes`, note counts 0→1 and 12→13.
- Spot-audited citations resolve exactly at the pinned tip: `scopes.py:66/:127/:155`,
  `settings.py:1003/:1006/:1009/:1052/:1054`, `test_router_scope_manifest.py:63/:252/:368/:531/:567`,
  `daemon/__init__.py:3`, `CHANGELOG.md:59/:63/:73/:77`.

## Known risks

1. **Board note `5182` carries an IMPRECISE parenthetical, and it is permanent.** It says "the release
   journal is measured stale on this host". The precise truth: the LIVE INSTALL's journal
   (`/home/nea/agents-ensemble/releases/state.json`) is authoritative — `current=v0.33.17`,
   `previous=v0.33.16`, 175 history entries; the SOURCE CHECKOUT's copy
   (`/home/nea/ensemble-src/releases/state.json`) is the stale one (`current=null`, 3 entries). The
   journal records PROMOTES, and the source tree's `0.33.20` runs ahead of it BY DESIGN because that
   cut is staged, not promoted. The note's decision-relevant conclusion is correct — the book stores
   the anchors and the change list belongs to the release lane's changelog and git — but the label
   "stale" is wrong for the live copy. `board_notes` is append-only, so this cannot be edited; a
   correction would need a THIRD appended note, which the commission did not authorize. The precise
   statement is in the amendment (§3.8, §6a(c)) and in evidence item 22.
2. **Path selection on the release journal is a live hazard.** Two copies disagree. A reader who
   consults the source-checkout copy gets null pointers and the wrong answer.
3. **The DDL proof's positive-control sample value uses the v-PREFIXED tag form** (`v0.33.9`) while the
   value the server actually stamps is the UNPREFIXED running version (`daemon/__init__.py` is
   `"0.33.20"`, the house's `binary_version` shape). Cosmetic — the column is TEXT either way — but a
   reader comparing the two could take the wrong shape.
4. **The plan's own line numbers are stale in at least five places** (the flag's operator route moved
   998→1003, 1003→1009, 1050→1054, and the plan's tip is `5078968882…`, not the pinned tip). The
   amendment says so at each site it touches; a reviewer may find others it did not touch.
5. **The slot label is contested.** The plan's §7 says `v0.33.7`; the card's dated correction-of-record
   notes carry the cut forward to `v0.33.10`. Note `5182` states both, because card titles are
   create-only.
6. **The fail-closed-under-auth-OFF recommendation DIVERGES from the house's default scope-gate
   inertness.** It is flagged for a ruling (§8a.3), not smuggled in.
7. **The §8a.3 recommendation to expose a derived CHANGELOG/git pointer is a design choice.** The
   front door may prefer the book to expose no pointer at all, which makes the read response smaller
   and the reader more lost.
8. **The route mount adds to two pinned census assertions** (mounts 43→44, declared routes 129→130).
   A same-commit obligation, and the easiest one to miss.
9. **The doc/fragment DDL seam is verified, not enforced.** It is byte-identical at merge, but nothing
   in the tree enforces that it STAYS identical. Any future edit to one side must re-verify the other.
10. **Two figure corrections were made against my own brief** and are now in the record: the
    undecorated-route count is 135 undecorated / 67 write-method (not "roughly a hundred"), and the
    release-journal premise applies to the source-checkout copy (not the live one).

## How to verify

Run on the MERGED tree, from the repository root:

```
# 1. the design-lane fence: only .agents/shared/planning/ changed
git diff --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb..HEAD | grep -v '^\.agents/shared/planning/'   # expect NO output
git diff --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb..HEAD | grep -E '^(daemon/|tests/|test/|frontend/|agents/|docs/)'   # expect NO output

# 2. the doc/fragment DDL seam is byte-identical
awk '/^CREATE TABLE IF NOT EXISTS deep_care_chapters/{f=1} f{print} /^CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_begin_version/{if(f)exit}' \
  .agents/shared/planning/deep-care-book/CHAPTERS-AMENDMENT.md > /tmp/a.txt
grep -vE '^\s*--' .agents/shared/planning/deep-care-book/chapters_ddl.fragment.sql \
  | sed -n '/CREATE TABLE/,/idx_deep_care_chapters_begin_version/p' > /tmp/b.txt
diff /tmp/a.txt /tmp/b.txt && sha256sum /tmp/b.txt   # expect: no diff, c34c6ffa3d4bf700...

# 3. the DDL proof reproduces (temp SQLite, never the live DB, never a HOME-derived path)
sed -n "/python3 - <<'PY'/,/^PY$/p" .agents/shared/planning/deep-care-book/evidence/ddl_proof.md \
  | sed '1d;$d' > /tmp/proof.py && python3 /tmp/proof.py
# expect: run1 no exception True / run2 no exception + digest identical True / positive control round-trip True
#         down removes table+indexes True / check7 comment hygiene True / check8 unrelated unchanged True

# 4. the two board notes are live, and the cards were never edited
export PGPASSWORD=$(grep '^POSTGRES_PASSWORD=' /home/nea/agents-ensemble/.env | cut -d= -f2)
psql -h 10.44.0.2 -p 5432 -U ensemble -d ensemble_prod -Atc \
  "select id, item_id, ts, author_instance, length(text), encode(sha256(convert_to(text,'UTF8')),'hex') from board_notes where id in (5182,5183) order by id;"
psql -h 10.44.0.2 -p 5432 -U ensemble -d ensemble_prod -Atc \
  "select id, updated_at, status from board_items where id in ('wi-1ac6692c','wi-9815d663') order by id;"
# expect: ids 5182/5183 with the sha256 values recorded in evidence/board_notes/readback_receipt.md
# expect: wi-1ac6692c updated_at 2026-01-02T13:05:13.115139+00:00, wi-9815d663 updated_at 2027-01-01T03:11:45.721144+00:00, both status todo

# 5. every claim in the amendment is re-derivable from the receipt ledger
#    (29 items, each with its exact command and its file:line)
sed -n '1,60p' .agents/shared/planning/deep-care-book/evidence/site_measurements.md
```

**What a verifier CANNOT verify from this tree** (because it does not exist yet): the SQLModel model
class, the operator route, the scope-manifest entry, the migration file, and any of the 24 §4a test
functions.

## Bash-raises used

**none.** Every command in this lane — including the four module briefs, the four merges, the
independent proof re-run, and the live read-back checks — ran under the default 600 s per-command
cap. No raise was requested from sonic-leader and none was consumed. No background `proc` was
required.

## Complexity self-assessment

**`medium`** — and this was the verdict BEFORE any module was dispatched, and it was not softened
afterwards. No override was applied.

Why `medium` and not `low`: the commission carries TWO authorized live-database writes (append-only
`board_notes` INSERTs with sha256 read-back proof), a genuine front-door authorization decision (a
new scope in a CLOSED v1 taxonomy), a cross-artifact consistency requirement (the DDL in §2.2a and
the machine-readable fragment must not drift), and a live-DB measurement component (the auth fence's
bearer-token and auth-enabled facts).

Why `medium` and not `high`: there is NO runtime code, NO migration file, NO release, NO stage and NO
trunk write; the whole commission decomposes into FOUR modules with DISJOINT file sets that all fit
one sonic-coder one-shot turn each, and all four merged without a single conflict.

What made it `medium` rather than `low` is recorded above rather than buried: the fence's depth
depends on a scope decision nobody has ratified, the change span's home is genuinely contested, and
the release-journal path hazard is a live trap for the next reader.
