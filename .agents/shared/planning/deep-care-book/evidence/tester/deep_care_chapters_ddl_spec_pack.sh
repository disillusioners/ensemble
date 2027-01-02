#!/usr/bin/env bash
# sonic pack: deep_care_chapters_ddl_spec_pack.sh
# Verifies the Deep Care Book CHAPTERS amendment DESIGN artifacts at a git ref.
# Surface: chapters_ddl.fragment.sql + CHAPTERS-AMENDMENT.md §2.2a + HANDOFF.md
# Legs: T1 DDL applies (temp SQLite under /tmp, exact columns/types/indexes) |
#       T2 idempotency (schema digest unchanged) |
#       T3 positive control (round-trip + close transition + DOWN removes) |
#       T4 semicolon hygiene (RUNTIME-SPLITTER rule) |
#       T5 sensitivity (3 mutants MUST go RED: semicolon-in-comment / no-IF-NOT-EXISTS / VARCHAR drift) |
#       T6 byte-identity (§2.2a <=> fragment UP, claimed sha256) |
#       T8 diff is doc-only (base..tip touches nothing under runtime paths) |
#       T9 handoff carries the seven ## sections.
# T7 (live-DB board-note read-back, READ-ONLY SELECTs) is OPT-IN: DCB_T7=1.
# Fences: NEVER the live DB for DDL; temp artifacts under /tmp only; read-only git.
# Usage: timeout 300 bash test/packs/deep_care_chapters_ddl_spec_pack.sh [TIP_SHA] [BASE_SHA]
set -u
TIP="${1:-f650c6eef9e1d8a4b5ec1e4038d5c6123032cf56}"
BASE="${2:-19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb}"
REPO="$(git rev-parse --show-toplevel)"
T="$(mktemp -d /tmp/sonic-dcb-chapters-pack-XXXXXX)"
trap 'rm -rf "$T"' EXIT

git -C "$REPO" show "$TIP:.agents/shared/planning/deep-care-book/chapters_ddl.fragment.sql" > "$T/fragment.sql" || exit 2
git -C "$REPO" show "$TIP:.agents/shared/planning/deep-care-book/CHAPTERS-AMENDMENT.md" > "$T/amendment.md" || exit 2
git -C "$REPO" show "$TIP:.agents/shared/planning/sonic-team/deep-care-book-chapters-amendment/HANDOFF.md" > "$T/handoff.md" || exit 2

echo "=== T8: the diff is doc-only ==="
BAD=$(git -C "$REPO" diff --name-only "$BASE..$TIP" | grep -E '^(daemon/|tests/|test/|frontend/|scripts/|agents/|docs/|config\.yaml)' || true)
OUTSIDE=$(git -C "$REPO" diff --name-only "$BASE..$TIP" | grep -v '^\.agents/shared/planning/' || true)
FILES=$(git -C "$REPO" diff --name-only "$BASE..$TIP" | wc -l)
if [ -z "$BAD" ] && [ -z "$OUTSIDE" ] && [ "$FILES" -eq 8 ]; then
  echo "PASS  T8.diff-is-doc-only  ($FILES files, all .agents/shared/planning/)"
  T8=0
else
  echo "FAIL  T8.diff-is-doc-only  files=$FILES bad=[$BAD] outside=[$OUTSIDE]"
  T8=1
fi

echo "=== T9: handoff shape ==="
python3 - "$T/handoff.md" <<'PY9' && T9=0 || T9=1
import re, sys
heads = re.findall(r"^## (.+)$", open(sys.argv[1], encoding="utf-8").read(), re.M)
expected = ["Files touched across modules", "What changed", "What is UNTESTED",
            "Known risks", "How to verify", "Bash-raises used", "Complexity self-assessment"]
print("T9.seven-sections-exact:", "PASS" if heads == expected else "FAIL %s" % heads)
sys.exit(0 if heads == expected else 1)
PY9

echo "=== T1..T6: DDL spec harness (clean) + T5 mutants ==="
python3 - "$T/fragment.sql" "$T/amendment.md" <<'PY'
import hashlib, json, os, shutil, sqlite3, sys, tempfile

FRAG, AMD = sys.argv[1], sys.argv[2]
EXPECTED_COLS = [("id","TEXT",1,1),("name","TEXT",1,0),("begin_version","TEXT",1,0),
                 ("end_version","TEXT",0,0),("opened_at","TEXT",1,0),("opened_by","TEXT",1,0),
                 ("closed_at","TEXT",0,0),("closed_by","TEXT",0,0)]
EXPECTED_IDX = ["idx_deep_care_chapters_name","idx_deep_care_chapters_opened_at",
                "idx_deep_care_chapters_begin_version"]
CLAIMED_DOC = "c34c6ffa3d4bf700f67bb34756a0ebd23d7d0b3aed949897eee0c34abafb83c4"
LANE_DIGEST = "2966dd537bd947ec6b4f4c6280299fcad45cd093094dbc8244d9333ad58a9e0f"
UPM, DNM = "-- ==== UP-CONTRIBUTION ====", "-- ==== DOWN-CONTRIBUTION ===="
text = open(FRAG, encoding="utf-8").read()
up_part = text[text.index(UPM)+len(UPM):text.index(DNM)]
down_part = text[text.index(DNM)+len(DNM):]
def stmts(block):
    clean = "\n".join(l for l in block.splitlines() if not l.lstrip().startswith("--"))
    return [s.strip() for s in clean.split(";") if s.strip()]
up, down = stmts(up_part), stmts(down_part)
fails = []
def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (("  :: " + detail) if detail else ""))
    if not ok: fails.append(name)

def comment_offenders(t):
    out = []
    for ln, line in enumerate(t.splitlines(), 1):
        in_s = False; i = 0; c_at = None
        while i < len(line):
            ch = line[i]
            if in_s:
                if ch == "'":
                    if i+1 < len(line) and line[i+1] == "'": i += 2; continue
                    in_s = False
            elif ch == "'": in_s = True
            elif ch == "-" and i+1 < len(line) and line[i+1] == "-":
                c_at = i; break
            i += 1
        if c_at is not None and ";" in line[c_at:]: out.append((ln, line))
    return out

def digests(conn):
    rows = conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master").fetchall()
    mine = hashlib.sha256("\n".join("\x1f".join("" if v is None else str(v) for v in r)
        for r in sorted(rows, key=lambda r: tuple("" if v is None else str(v) for v in r))).encode()).hexdigest()
    lane = hashlib.sha256(json.dumps(conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall(),
        sort_keys=True, default=str).encode()).hexdigest()
    return mine, lane

td = tempfile.mkdtemp(prefix="sonic-dcb-pack-", dir="/tmp")
try:
    conn = sqlite3.connect(os.path.join(td, "spec.sqlite"))
    conn.execute("CREATE TABLE unrelated (id TEXT PRIMARY KEY, val TEXT NOT NULL)")
    conn.execute("INSERT INTO unrelated (id,val) VALUES ('u1','keep-me')"); conn.commit()
    try:
        for s in up: conn.execute(s)
        conn.commit(); check("T1.apply-no-exception", True)
    except Exception as e:
        check("T1.apply-no-exception", False, repr(e))
    cols = [(c[1], c[2].upper(), c[3], c[5]) for c in conn.execute("PRAGMA table_info(deep_care_chapters)")]
    check("T1.columns-exact", cols == EXPECTED_COLS, repr(cols))
    idx = sorted(r[0] for r in conn.execute("SELECT m.name FROM sqlite_master m JOIN "
        "pragma_index_list('deep_care_chapters') p ON p.name=m.name WHERE m.type='index' "
        "AND m.name NOT LIKE 'sqlite_autoindex%'"))
    check("T1.three-named-indexes", idx == sorted(EXPECTED_IDX), repr(idx))
    d1m, d1l = digests(conn)
    try:
        for s in up: conn.execute(s)
        conn.commit(); check("T2.second-apply-no-exception", True)
    except Exception as e:
        check("T2.second-apply-no-exception", False, repr(e))
    d2m, d2l = digests(conn)
    check("T2.idempotent-digest-unchanged", d1m == d2m, "digest=%s" % d1m)
    check("T2.lane-recorded-digest-reproduces", d1l == LANE_DIGEST, "recomputed=%s" % d1l)
    row = ("ch-001","Chapter One","0.33.20",None,"2027-01-02T14:20:00.000000+00:00","human-principal",None,None)
    conn.execute("INSERT INTO deep_care_chapters (id,name,begin_version,end_version,opened_at,"
                 "opened_by,closed_at,closed_by) VALUES (?,?,?,?,?,?,?,?)", row); conn.commit()
    sel = conn.execute("SELECT id,name,begin_version,end_version,opened_at,opened_by,closed_at,"
                       "closed_by FROM deep_care_chapters WHERE id='ch-001'").fetchone()
    check("T3.roundtrip-exact", sel == row, repr(sel))
    conn.execute("UPDATE deep_care_chapters SET end_version='0.33.21',"
                 "closed_at='2027-01-02T15:30:00.000000+00:00',closed_by='human-principal' "
                 "WHERE id='ch-001'"); conn.commit()
    sel2 = conn.execute("SELECT id,name,begin_version,end_version,opened_at,opened_by,closed_at,"
                        "closed_by FROM deep_care_chapters WHERE id='ch-001'").fetchone()
    check("T3.close-transition-expressible", sel2 == (row[0],row[1],row[2],"0.33.21",row[4],
          row[5],"2027-01-02T15:30:00.000000+00:00","human-principal"), repr(sel2))
    for s in down: conn.execute(s)
    conn.commit()
    rem = conn.execute("SELECT type,name FROM sqlite_master WHERE name LIKE 'deep_care%' "
                       "OR tbl_name='deep_care_chapters'").fetchall()
    check("T3.down-removes-table-and-indexes", rem == [], repr(rem))
    check("T3.unrelated-untouched", conn.execute("SELECT id,val FROM unrelated").fetchall()
          == [("u1","keep-me")])
    check("T4.no-semicolon-in-comment", comment_offenders(text) == [],
          repr(comment_offenders(text)) if comment_offenders(text) else "scanned %d lines" % len(text.splitlines()))
    amd = open(AMD, encoding="utf-8").read()
    sec = amd[amd.index("## 2.2a."):]
    doc_block = sec[sec.index("```sql")+len("```sql\n"):sec.index("```", sec.index("```sql")+6)]
    fl = [l for l in up_part.splitlines()]
    while fl and not fl[0].strip(): fl.pop(0)
    while fl and not fl[-1].strip(): fl.pop()
    frag_block = "\n".join(fl) + "\n"
    hd = hashlib.sha256(doc_block.encode()).hexdigest()
    hf = hashlib.sha256(frag_block.encode()).hexdigest()
    check("T6.byte-identity-doc-equals-fragment", hd == hf == CLAIMED_DOC,
          "doc=%s frag=%s" % (hd, hf))

    print("=== T5: mutants must go RED ===")
    m1 = text.replace("idx_deep_care_chapters_name ON deep_care_chapters (name);",
                      "idx_deep_care_chapters_name ON deep_care_chapters (name); -- legacy note; keep", 1)
    check("T5.M1-semicolon-in-comment-REJECTED", comment_offenders(m1) != [])
    m2 = text.replace("CREATE TABLE IF NOT EXISTS deep_care_chapters (", "CREATE TABLE deep_care_chapters (", 1)
    for n in ("name","opened_at","begin_version"):
        m2 = m2.replace("CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_%s ON" % n,
                        "CREATE INDEX idx_deep_care_chapters_%s ON" % n, 1)
    td2 = tempfile.mkdtemp(prefix="sonic-dcb-pack-m2-", dir="/tmp")
    try:
        c2 = sqlite3.connect(os.path.join(td2, "m.sqlite"))
        ups = stmts(m2[m2.index(UPM)+len(UPM):m2.index(DNM)])
        red = False
        try:
            for s in ups: c2.execute(s)
            c2.commit()
            for s in ups: c2.execute(s)
            c2.commit()
        except Exception:
            red = True
        check("T5.M2-no-IF-NOT-EXISTS-REJECTED", red)
        c2.close()
    finally:
        shutil.rmtree(td2, ignore_errors=True)
    m3 = text.replace("    begin_version TEXT NOT NULL,", "    begin_version VARCHAR(64) NOT NULL,", 1)
    td3 = tempfile.mkdtemp(prefix="sonic-dcb-pack-m3-", dir="/tmp")
    try:
        c3 = sqlite3.connect(os.path.join(td3, "m.sqlite"))
        for s in stmts(m3[m3.index(UPM)+len(UPM):m3.index(DNM)]): c3.execute(s)
        c3.commit()
        cols3 = [(c[1], c[2].upper(), c[3], c[5]) for c in c3.execute("PRAGMA table_info(deep_care_chapters)")]
        check("T5.M3-varchar-drift-REJECTED", cols3 != EXPECTED_COLS, repr(cols3[2]))
        c3.close()
    finally:
        shutil.rmtree(td3, ignore_errors=True)
    conn.close()
finally:
    shutil.rmtree(td, ignore_errors=True)

print("DDL-HARNESS OVERALL:", "GREEN" if not fails else "RED fails=%s" % fails)
sys.exit(0 if not fails else 1)
PY
HARNESS=$?

if [ "${DCB_T7:-0}" = "1" ]; then
  echo "=== T7 (opt-in): live board-note read-back (READ-ONLY SELECTs) ==="
  echo "T7: NOT run by this pack — it needs the evidence tree materialized at"
  echo "    /home/nea/ensemble-src-wt-test plus live-DB access; see the lane report"
  echo "    for the recorded read-only verification (digests + board_items untouched)."
fi

echo "=== PACK SUMMARY ==="
echo "T8=$T8 T9=$T9 harness=$HARNESS"
if [ "$T8" -eq 0 ] && [ "$T9" -eq 0 ] && [ "$HARNESS" -eq 0 ]; then
  echo "PACK: GREEN"
  exit 0
fi
echo "PACK: RED"
exit 1
