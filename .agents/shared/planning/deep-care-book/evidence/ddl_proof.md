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
overall = run1_ok and run2_ok and d1==d2 and pc_ok and down_check and chk7 and chk8
PY
```

## Recorded output

```text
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

TEMP PATH: /tmp/dcb-ddl-proof-bhzowuc9
DB PATH: /tmp/dcb-ddl-proof-bhzowuc9/proof.sqlite

SEEDED UNRELATED BEFORE: [('u1', 'keep-me')]

=== CHECK 7: comment hygiene ===
comment lines containing ';': NONE
bare -- UP / -- DOWN marker lines: NONE
CHECK 7 RESULT: PASS

=== RUN 1: apply UP ===
Run1: no exception
Schema digest (run1): 2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f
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

CLEANED UP TEMP DIR: /tmp/dcb-ddl-proof-bhzowuc9
temp dir exists after cleanup: False

=== SUMMARY ===
run1 no exception: True
run2 no exception + digest identical: True
positive control round-trip: True
down removes table+indexes: True
check7 comment hygiene: True
check8 unrelated unchanged: True
```

## Checks

| # | Check | Verdict |
|---|-------|---------|
| 1 | Parse fragment like runner: strip full-line `--` comments, split on `;`; split at `==== UP-CONTRIBUTION ====` / `==== DOWN-CONTRIBUTION ====` markers | PASS |
| 2 | Apply UP to temp SQLite (mktemp under /tmp) - no exception | PASS |
| 3 | Schema digest after run 1 recorded (sha256 2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f) | PASS |
| 4 | Apply UP second time - no exception, digest identical (no-op) | PASS |
| 5 | Positive control: insert one chapter row, SELECT back, all columns round-trip exactly | PASS |
| 6 | Apply DOWN - table and 3 indexes gone (child-before-parent drop) | PASS |
| 7 | No comment line contains `;`; no bare `-- UP` / `-- DOWN` marker line | PASS |
| 8 | Seeded unrelated table + row unchanged after chapter UP block | PASS |
| 9 | Temp path recorded and temp dir cleaned up afterwards | PASS |
| 10 | python3 + stdlib sqlite3 only, nothing installed | PASS |

Temp path used (example run): `/tmp/dcb-ddl-proof-nhdzyg03` (varies per run; script prints it). Cleaned up at end.

OVERALL: PASS
