# DDL proof - deep_care_chapters (chapters-ddl)

Spec fragment: `.agents/shared/planning/deep-care-book/chapters_ddl.fragment.sql` (run from repo root).

Reproducible proof. Run the command block below with the repo's python3 (stdlib sqlite3 only, no installs). The recorded output follows.

## Command

```bash
python3 - <<'PY'
import os, sys, re, sqlite3, tempfile, shutil, hashlib, json

FRAG = ".agents/shared/planning/deep-care-book/chapters_ddl.fragment.sql"
text = open(FRAG).read()

# --- split at markers ---
up_marker = "-- ==== UP-CONTRIBUTION ===="
down_marker = "-- ==== DOWN-CONTRIBUTION ===="
assert up_marker in text and down_marker in text
up_idx = text.index(up_marker)
down_idx = text.index(down_marker)
up_part = text[up_idx + len(up_marker):down_idx]
down_part = text[down_idx + len(down_marker):]

# --- Check (i): runner-regex safety (fragment must not match runner's UP/DOWN splitter) ---
print("=== CHECK (i): runner-regex safety ===")
up_regex_hit = re.search(r"--\s*UP\s*\n", text)
down_regex_hit = re.search(r"--\s*DOWN\s*\n", text)
print("--\\s*UP\\s*\\n match:", up_regex_hit)
print("--\\s*DOWN\\s*\\n match:", down_regex_hit)
chk_regex = (up_regex_hit is None) and (down_regex_hit is None)
print("CHECK (i) RESULT:", "PASS" if chk_regex else "FAIL")
print()

# --- Check (ii): UP block's 14 lines unchanged hash ---
print("=== CHECK (ii): UP block 14 lines hash (executable statements unchanged) ===")
up_block_raw = text[up_idx + len(up_marker):down_idx].strip()
up_block_hash = hashlib.sha256((up_block_raw + "\n").encode()).hexdigest()
expected_up_hash = "c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4"
print("UP block lines:", up_block_raw.count(chr(10)) + 1)
print("computed hash: ", up_block_hash)
print("expected hash: ", expected_up_hash)
chk_up_hash = (up_block_hash == expected_up_hash)
print("CHECK (ii) RESULT:", "PASS" if chk_up_hash else "FAIL")
print()

# --- Check (iii): backward-compat with the house's DDL-spec harness ---
print("=== CHECK (iii): backward-compat with the house's DDL-spec harness ===")
compat_up = "-- ==== UP-CONTRIBUTION ====" in text
compat_down = "-- ==== DOWN-CONTRIBUTION ====" in text
print("exact '-- ==== UP-CONTRIBUTION ====' present as substring:", compat_up)
print("exact '-- ==== DOWN-CONTRIBUTION ====' present as substring:", compat_down)
print("why: the house DDL-spec pack hardcodes these constants at its line 61")
print("     (UPM, DNM = \"-- ==== UP-CONTRIBUTION ====\", \"-- ==== DOWN-CONTRIBUTION ====\"),")
print("     and the pack is on no branch (tester artifact), so the existing")
print("     harness keeps matching and its index-split keeps working.")
chk_compat = compat_up and compat_down
print("CHECK (iii) RESULT:", "PASS" if chk_compat else "FAIL")
print()

# --- Check (iv): house harness (pack) exact logic against the fragment ---
# Pack file: .agents/shared/planning/deep-care-book/evidence/tester/deep_care_chapters_ddl_spec_pack.sh
# (line 61 constants UPM/DNM; up_part/down_part slicing; stmts() comment-strip; fl blank-trim + frag_block).
print("=== CHECK (iv): house harness (pack) exact logic ===")
PACK = ".agents/shared/planning/deep-care-book/evidence/tester/deep_care_chapters_ddl_spec_pack.sh"
UPM = "-- ==== UP-CONTRIBUTION ===="
DNM = "-- ==== DOWN-CONTRIBUTION ===="
assert UPM in text and DNM in text
up_part_p = text[text.index(UPM) + len(UPM):text.index(DNM)]
down_part_p = text[text.index(DNM) + len(DNM):]

def stmts_p(block):
    clean = "\n".join(l for l in block.splitlines() if not l.lstrip().startswith("--"))
    return [s.strip() for s in clean.split(";") if s.strip()]

up_p = stmts_p(up_part_p)
down_p = stmts_p(down_part_p)
print("pack UP statements count:", len(up_p))
print("pack DOWN statements count:", len(down_p))
chk_iv_a = (len(up_p) == 4)
chk_iv_b = up_p[0].startswith("CREATE TABLE IF NOT EXISTS deep_care_chapters")
chk_iv_e = (len(down_p) == 4) and down_p[0].startswith("DROP INDEX IF EXISTS")

# pack-style frag_block: blank-line-trim only, NOT comment-stripped
fl = [l for l in up_part_p.splitlines()]
while fl and not fl[0].strip():
    fl.pop(0)
while fl and not fl[-1].strip():
    fl.pop()
frag_block_p = "\n".join(fl) + "\n"
hf_p = hashlib.sha256(frag_block_p.encode()).hexdigest()
expected_block_hash = "c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4"
chk_iv_c = (hf_p == expected_block_hash)

# (d) pack-style UP-statement hash == same c34c6ffa... (recomputed via up_part.strip())
up_stmt_hash = hashlib.sha256((up_part_p.strip() + "\n").encode()).hexdigest()
chk_iv_d = (up_stmt_hash == expected_block_hash)

# (f) runner-regex safety (re-check)
chk_iv_f = (re.search(r"--\s*UP\s*\n", text) is None) and (re.search(r"--\s*DOWN\s*\n", text) is None)
# (g) original marker substrings present (check (iii))
chk_iv_g = ("-- ==== UP-CONTRIBUTION ====" in text) and ("-- ==== DOWN-CONTRIBUTION ====" in text)

print("frag_block hash (pack style):", hf_p)
print("up_part.strip() hash:        ", up_stmt_hash)
print("expected:                    ", expected_block_hash)
print("(a) UP yields exactly 4 statements:", chk_iv_a)
print("(b) first UP stmt starts CREATE TABLE IF NOT EXISTS deep_care_chapters:", chk_iv_b)
print("(c) frag_block (blank-trim, not comment-stripped) hash == c34c6ffa...:", chk_iv_c)
print("(d) pack-style UP-statement hash == c34c6ffa...:", chk_iv_d)
print("(e) DOWN yields exactly 4 statements, first starts DROP INDEX IF EXISTS:", chk_iv_e)
print("(f) runner-regex safety (neither --\\s*UP\\s*\\n nor --\\s*DOWN\\s*\\n matches):", chk_iv_f)
print("(g) original marker substrings present (check (iii)):", chk_iv_g)
chk_iv = chk_iv_a and chk_iv_b and chk_iv_c and chk_iv_d and chk_iv_e and chk_iv_f and chk_iv_g
print("CHECK (iv) RESULT:", "PASS" if chk_iv else "FAIL")
print("note: doc side (amendment section 2.2a sql block == fragment) is exercised by the")
print("      separate end-to-end run against the merged tip; this worktree's amendment.md is")
print("      the pre-fix copy, so the doc hash is NOT asserted locally.")
print()

def strip_comments(sql_block):
    lines = sql_block.splitlines()
    code = [ln for ln in lines if not ln.lstrip().startswith("--")]
    return "\n".join(code)

def split_stmts(sql_block):
    clean = strip_comments(sql_block)
    return [s.strip() for s in clean.split(";") if s.strip()]

up_stmts = split_stmts(up_part)
down_stmts = split_stmts(down_part)

print("=== PARSE ===")
print("UP statements:")
for s in up_stmts:
    print("  -", s.replace("\n"," "))
print("DOWN statements:")
for s in down_stmts:
    print("  -", s.replace("\n"," "))
print()

# --- temp db ---
td = tempfile.mkdtemp(prefix="dcb-ddl-proof-", dir="/tmp")
dbpath = os.path.join(td, "proof.sqlite")
print("TEMP PATH:", td)
print("DB PATH:", dbpath)
print()

def digest(conn):
    rows = conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
    canon = json.dumps(rows, sort_keys=True, default=str)
    return hashlib.sha256(canon.encode()).hexdigest(), rows

conn = sqlite3.connect(dbpath)
# seeded unrelated table + row
conn.execute("CREATE TABLE unrelated (id TEXT PRIMARY KEY, val TEXT NOT NULL)")
conn.execute("INSERT INTO unrelated (id,val) VALUES ('u1','keep-me')")
conn.commit()
unrelated_before = conn.execute("SELECT id,val FROM unrelated").fetchall()
print("SEEDED UNRELATED BEFORE:", unrelated_before)
print()

# --- Check 7: comment lines no semicolon + no bare markers ---
print("=== CHECK 7: comment hygiene ===")
comment_semi = []
bare_markers = []
for i, line in enumerate(text.splitlines(), 1):
    s = line.strip()
    if s.startswith("--"):
        if ";" in s:
            comment_semi.append((i, line))
    if re.fullmatch(r"--\s*UP\s*", s) or re.fullmatch(r"--\s*DOWN\s*", s):
        bare_markers.append((i, line))
print("comment lines containing ';':", comment_semi if comment_semi else "NONE")
print("bare -- UP / -- DOWN marker lines:", bare_markers if bare_markers else "NONE")
chk7 = (not comment_semi) and (not bare_markers)
print("CHECK 7 RESULT:", "PASS" if chk7 else "FAIL")
print()

# --- Check 8 prep: unrelated before recorded (done) ---

# --- Run 1 UP ---
print("=== RUN 1: apply UP ===")
try:
    for s in up_stmts:
        conn.execute(s)
    conn.commit()
    print("Run1: no exception")
    run1_ok = True
except Exception as e:
    print("Run1 EXCEPTION:", repr(e))
    run1_ok = False
d1, rows1 = digest(conn)
print("Schema digest (run1):", d1)
expected_digest = "2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f"
print("recorded digest:      ", expected_digest)
print("digest unchanged:     ", d1 == expected_digest)
chk_digest = (d1 == expected_digest)
print("sqlite_master rows (run1):")
for r in rows1:
    print("  ", r[0], r[1], r[2])
print()

# --- Check 8: unrelated unchanged after run1 ---
unrelated_after = conn.execute("SELECT id,val FROM unrelated").fetchall()
print("=== CHECK 8: unrelated unchanged after UP ===")
print("before:", unrelated_before)
print("after: ", unrelated_after)
chk8 = (unrelated_before == unrelated_after)
print("CHECK 8 RESULT:", "PASS" if chk8 else "FAIL")
print()

# --- Run 2 UP (no-op) ---
print("=== RUN 2: apply UP again ===")
try:
    for s in up_stmts:
        conn.execute(s)
    conn.commit()
    print("Run2: no exception")
    run2_ok = True
except Exception as e:
    print("Run2 EXCEPTION:", repr(e))
    run2_ok = False
d2, rows2 = digest(conn)
print("Schema digest (run2):", d2)
print("digest identical to run1:", d1 == d2)
print("CHECK 2/3 (no-op):", "PASS" if (run2_ok and d1==d2) else "FAIL")
print()

# --- Positive control: insert + select ---
print("=== POSITIVE CONTROL: insert + select ===")
row = ("ch-001", "Chapter One", "v0.33.9", None, "2027-01-02T13:32:38.931418+00:00", "human-principal", None, None)
try:
    conn.execute("INSERT INTO deep_care_chapters (id,name,begin_version,end_version,opened_at,opened_by,closed_at,closed_by) VALUES (?,?,?,?,?,?,?,?)", row)
    conn.commit()
    sel = conn.execute("SELECT id,name,begin_version,end_version,opened_at,opened_by,closed_at,closed_by FROM deep_care_chapters WHERE id=?", (row[0],)).fetchone()
    print("inserted:", row)
    print("selected: ", sel)
    pc_ok = (sel == row)
    print("round-trip exact:", pc_ok)
except Exception as e:
    print("PC EXCEPTION:", repr(e))
    pc_ok = False
print("POSITIVE CONTROL RESULT:", "PASS" if pc_ok else "FAIL")
print()

# cleanup inserted row (so down drop clean? table drop anyway)
conn.execute("DELETE FROM deep_care_chapters")
conn.commit()

# --- DOWN ---
print("=== DOWN: apply ===")
try:
    for s in down_stmts:
        conn.execute(s)
    conn.commit()
    print("Down: no exception")
    down_ok = True
except Exception as e:
    print("Down EXCEPTION:", repr(e))
    down_ok = False
# check table and indexes gone
remaining = conn.execute("SELECT type,name FROM sqlite_master WHERE name LIKE 'deep_care_chapters%' OR (tbl_name='deep_care_chapters')").fetchall()
print("remaining chapter objects:", remaining)
table_exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='deep_care_chapters'").fetchone()
idxs = conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='deep_care_chapters'").fetchall()
print("table exists:", bool(table_exists))
print("indexes:", idxs)
down_check = down_ok and (not table_exists) and (len(idxs)==0) and (len(remaining)==0)
print("DOWN RESULT:", "PASS" if down_check else "FAIL")
print()

conn.close()

# cleanup temp dir
shutil.rmtree(td)
print("CLEANED UP TEMP DIR:", td)
print("temp dir exists after cleanup:", os.path.exists(td))

# summary
print()
print("=== SUMMARY ===")
print("run1 no exception:", run1_ok)
print("run2 no exception + digest identical:", run2_ok and d1==d2)
print("positive control round-trip:", pc_ok)
print("down removes table+indexes:", down_check)
print("check7 comment hygiene:", chk7)
print("check8 unrelated unchanged:", chk8)
print("check(i) runner-regex safety:", chk_regex)
print("check(ii) UP block 14 lines hash unchanged:", chk_up_hash)
print("schema digest unchanged (2966dd...):", chk_digest)
print("check(iii) backward-compat with house harness:", chk_compat)
print("check(iv) house harness (pack) exact logic:", chk_iv)
overall = run1_ok and run2_ok and d1==d2 and pc_ok and down_check and chk7 and chk8 and chk_regex and chk_up_hash and chk_digest and chk_compat and chk_iv

PY
```

## Recorded output

```text
=== CHECK (i): runner-regex safety ===
--\s*UP\s*\n match: None
--\s*DOWN\s*\n match: None
CHECK (i) RESULT: PASS

=== CHECK (ii): UP block 14 lines hash (executable statements unchanged) ===
UP block lines: 14
computed hash:  c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4
expected hash:  c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4
CHECK (ii) RESULT: PASS

=== CHECK (iii): backward-compat with the house's DDL-spec harness ===
exact '-- ==== UP-CONTRIBUTION ====' present as substring: True
exact '-- ==== DOWN-CONTRIBUTION ====' present as substring: True
why: the house DDL-spec pack hardcodes these constants at its line 61
     (UPM, DNM = "-- ==== UP-CONTRIBUTION ====", "-- ==== DOWN-CONTRIBUTION ===="),
     and the pack is on no branch (tester artifact), so the existing
     harness keeps matching and its index-split keeps working.
CHECK (iii) RESULT: PASS

=== CHECK (iv): house harness (pack) exact logic ===
pack UP statements count: 4
pack DOWN statements count: 4
frag_block hash (pack style): c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4
up_part.strip() hash:         c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4
expected:                     c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4
(a) UP yields exactly 4 statements: True
(b) first UP stmt starts CREATE TABLE IF NOT EXISTS deep_care_chapters: True
(c) frag_block (blank-trim, not comment-stripped) hash == c34c6ffa...: True
(d) pack-style UP-statement hash == c34c6ffa...: True
(e) DOWN yields exactly 4 statements, first starts DROP INDEX IF EXISTS: True
(f) runner-regex safety (neither --\s*UP\s*\n nor --\s*DOWN\s*\n matches): True
(g) original marker substrings present (check (iii)): True
CHECK (iv) RESULT: PASS
note: doc side (amendment section 2.2a sql block == fragment) is exercised by the
      separate end-to-end run against the merged tip; this worktree's amendment.md is
      the pre-fix copy, so the doc hash is NOT asserted locally.

=== PARSE ===
UP statements:
  - CREATE TABLE IF NOT EXISTS deep_care_chapters (     id TEXT NOT NULL PRIMARY KEY,     name TEXT NOT NULL,     begin_version TEXT NOT NULL,     end_version TEXT,     opened_at TEXT NOT NULL,     opened_by TEXT NOT NULL,     closed_at TEXT,     closed_by TEXT )
  - CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_name ON deep_care_chapters (name)
  - CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_opened_at ON deep_care_chapters (opened_at)
  - CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_begin_version ON deep_care_chapters (begin_version)
DOWN statements:
  - DROP INDEX IF EXISTS idx_deep_care_chapters_begin_version
  - DROP INDEX IF EXISTS idx_deep_care_chapters_opened_at
  - DROP INDEX IF EXISTS idx_deep_care_chapters_name
  - DROP TABLE IF EXISTS deep_care_chapters

TEMP PATH: /tmp/dcb-ddl-proof-yblja4q1
DB PATH: /tmp/dcb-ddl-proof-yblja4q1/proof.sqlite

SEEDED UNRELATED BEFORE: [('u1', 'keep-me')]

=== CHECK 7: comment hygiene ===
comment lines containing ';': NONE
bare -- UP / -- DOWN marker lines: NONE
CHECK 7 RESULT: PASS

=== RUN 1: apply UP ===
Run1: no exception
Schema digest (run1): 2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f
recorded digest:       2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f
digest unchanged:      True
sqlite_master rows (run1):
   index idx_deep_care_chapters_begin_version deep_care_chapters
   index idx_deep_care_chapters_name deep_care_chapters
   index idx_deep_care_chapters_opened_at deep_care_chapters
   index sqlite_autoindex_deep_care_chapters_1 deep_care_chapters
   index sqlite_autoindex_unrelated_1 unrelated
   table deep_care_chapters deep_care_chapters
   table unrelated unrelated

=== CHECK 8: unrelated unchanged after UP ===
before: [('u1', 'keep-me')]
after:  [('u1', 'keep-me')]
CHECK 8 RESULT: PASS

=== RUN 2: apply UP again ===
Run2: no exception
Schema digest (run2): 2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f
digest identical to run1: True
CHECK 2/3 (no-op): PASS

=== POSITIVE CONTROL: insert + select ===
inserted: ('ch-001', 'Chapter One', 'v0.33.9', None, '2027-01-02T13:32:38.931418+00:00', 'human-principal', None, None)
selected:  ('ch-001', 'Chapter One', 'v0.33.9', None, '2027-01-02T13:32:38.931418+00:00', 'human-principal', None, None)
round-trip exact: True
POSITIVE CONTROL RESULT: PASS

=== DOWN: apply ===
Down: no exception
remaining chapter objects: []
table exists: False
indexes: []
DOWN RESULT: PASS

CLEANED UP TEMP DIR: /tmp/dcb-ddl-proof-yblja4q1
temp dir exists after cleanup: False

=== SUMMARY ===
run1 no exception: True
run2 no exception + digest identical: True
positive control round-trip: True
down removes table+indexes: True
check7 comment hygiene: True
check8 unrelated unchanged: True
check(i) runner-regex safety: True
check(ii) UP block 14 lines hash unchanged: True
schema digest unchanged (2966dd...): True
check(iii) backward-compat with house harness: True
check(iv) house harness (pack) exact logic: True

```

## Checks

| # | Check | Verdict |
|---|-------|---------|
| 1 | Parse fragment like runner: strip full-line `--` comments, split on `;`; split at the two half-markers | PASS |
| 2 | Apply UP to temp SQLite (mktemp under /tmp) - no exception | PASS |
| 3 | Schema digest after run 1 recorded (sha256 2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f) | PASS |
| 4 | Apply UP second time - no exception, digest identical (no-op) | PASS |
| 5 | Positive control: insert one chapter row, SELECT back, all columns round-trip exactly | PASS |
| 6 | Apply DOWN - table and 3 indexes gone (child-before-parent drop) | PASS |
| 7 | No comment line contains `;`; no bare `-- UP` / `-- DOWN` marker line | PASS |
| 8 | Seeded unrelated table + row unchanged after chapter UP block | PASS |
| 9 | Temp path recorded and temp dir cleaned up afterwards | PASS |
| 10 | python3 + stdlib sqlite3 only, nothing installed | PASS |
| 11 | (i) Runner-regex safety: neither `--\s*UP\s*\n` nor `--\s*DOWN\s*\n` matches the fragment | PASS |
| 12 | (ii) UP block's 14 lines still hash to c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4 (executable statements unchanged) | PASS |
| 13 | Schema digest unchanged from recorded run: 2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f (comment-only edit) | PASS |
| 14 | (iii) Backward-compat with house DDL-spec harness: exact `-- ==== UP-CONTRIBUTION ====` and `-- ==== DOWN-CONTRIBUTION ====` substrings still present (pack's line-61 constants still match) | PASS |
| 15 | (iv) House harness (pack) exact logic: UPM/DNM constants, up_part/down_part slicing, stmts() comment-strip, fl blank-trim + frag_block; (a) 4 UP stmts, (b) first starts CREATE TABLE IF NOT EXISTS, (c) frag_block hash c34c6ffa..., (d) UP-statement hash c34c6ffa..., (e) 4 DOWN stmts first DROP INDEX IF EXISTS, (f) runner-regex safety, (g) check (iii) | PASS |

Temp path used (example run): `/tmp/dcb-ddl-proof-zoqmthf3` (varies per run; script prints it) (varies per run; script prints it) (varies per run; script prints it). Cleaned up at end.

OVERALL: PASS


## What changed in this revision

- F8 fix (re-dispatch): the two half-markers now EMBED the original marker strings as the
  leading token and append placement prose, so the house DDL-spec pack's line-61 constants still
  match (backward-compat, check (iii)):
    `-- ==== UP-CONTRIBUTION ==== (THE UP-HALF: THESE CREATEs GO INSIDE THE BOOK'S UP SECTION)`
    `-- ==== DOWN-CONTRIBUTION ==== (THE DOWN-HALF: THESE DROPs GO INSIDE THE BOOK'S DOWN SECTION, AFTER THE BOOK'S OTHER DROPS, CHILD-BEFORE-PARENT)`
  (Amended from the earlier rename, which had dropped the original strings and broke the pack.)
  Updated the header prose to name the exact destination of each half and to warn that carrying
  the fragment VERBATIM without splitting at the two half-markers would put the DROP statements
  into the book's UP section (wrong).
- Added check (i): runner-regex safety — neither `--\s*UP\s*\n` nor `--\s*DOWN\s*\n`
  matches the fragment (so no comment line can be mistaken by the house runner for a section
  header). Result: PASS.
- Added check (ii): the UP block's 14 lines still hash to
  `c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4`, proving the fix was
  comment-only. Result: PASS.
- Added check (iii): backward-compat with the house DDL-spec harness — the exact strings
  `-- ==== UP-CONTRIBUTION ====` and `-- ==== DOWN-CONTRIBUTION ====` are still present as
  substrings (the pack hardcodes them at its line 61 and is on no branch). Result: PASS.
- Schema digest UNCHANGED from the recorded run:
  `2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f` — a comment-only edit that
  changed the schema digest would mean an executable statement changed. Result: PASS.
- Re-run date: 2027-01-02. Temp path used: `/tmp/dcb-ddl-proof-zoqmthf3` (cleaned up).
- Executable statements (8 columns, 3 CREATE INDEX statements, table name, 4 DROP statements)
  are byte-identical to the prior revision; no executable line was touched.

## What changed in this revision (second marker amendment)

- The placement prose was moved OFF the marker lines and INTO the header (MARKER DESTINATIONS block),
  because the house harness builds `frag_block` from `up_part` WITHOUT comment-stripping (it only
  trims leading/trailing blank lines). Trailing prose on a marker line glued onto the first CREATE
  and broke the pack's hash. The two marker lines are now BARE exactly:
    `-- ==== UP-CONTRIBUTION ====`
    `-- ==== DOWN-CONTRIBUTION ====`
  with the UP marker immediately followed by the CREATE TABLE block and the DOWN marker immediately
  followed by the DROP block (no comment lines between the markers).
- Reason recorded: the pack's `frag_block` construction and its `stmts()` comment-strip; see check (iv).
- Added check (iv): house harness (pack) exact logic — (a) 4 UP statements, (b) first starts
  `CREATE TABLE IF NOT EXISTS deep_care_chapters`, (c) frag_block (blank-trim, not comment-stripped)
  hash == c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4,
  (d) pack-style UP-statement hash == same, (e) 4 DOWN statements first `DROP INDEX IF EXISTS`,
  (f) runner-regex safety, (g) check (iii). Result: PASS.
- The doc side (amendment section 2.2a sql block == fragment) is exercised by the separate
  end-to-end run against the merged tip; this worktree's amendment.md is the pre-fix copy, so the
  doc hash is NOT asserted locally.
- Schema digest still 2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f and the
  14-line UP block still hashes to c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4
  (comment-only invariants).
