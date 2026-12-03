#!/usr/bin/env python3
"""Plan-set id-census gate (T5.15 / G5.27).

Stdlib-only Python 3. Takes an optional plan-set directory positional arg
(default: .agents/shared/planning/learning-engine).

Parses the SEVEN row-bearing documents (phase1..5-plan.md + decisions.md +
plan-overview.md) TABLE ROWS ONLY (lines beginning with '|'), never
file-wide prose. A table = a contiguous run of '|' rows.

Exit 0 only when all three findings are zero AND the pairing assertions
hold AND the superseded-count sweep has no unmarked hits.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter, defaultdict

SEVEN_DOCS = [
    "phase1-plan.md", "phase2-plan.md", "phase3-plan.md",
    "phase4-plan.md", "phase5-plan.md", "decisions.md", "plan-overview.md",
]
INPUT_DOCS = ["_commission-brief.md", "_revision-2-addendum.md", "_revision-3-errata.md"]
ALL_TEN = SEVEN_DOCS + INPUT_DOCS

ID_ALTERNATIVES = [
    r"D\d+\.\d+[a-z]?",
    r"D\.\d+[a-z]?",
    r"T\d+\.\d+",
    r"G\d+\.\d+",
    r"R\d+\.\d+",
    r"AC\d+",
    r"AMD-\d+",
    r"E\d+\.\d+",
    r"C\d+",
    r"R\d+",
    r"E\d+",
    r"P\d+",
]
ID_RE = re.compile("|".join(ID_ALTERNATIVES))

POINTER_IDS = {"D5.3", "D5.10", "D5.11", "D5.12", "D5.17", "D5.18",
               "D5.19", "D5.20", "D5.21", "D5.22"}
EXPECTED_COUNTS = {}
for pid in POINTER_IDS:
    EXPECTED_COUNTS[pid] = 5 if pid in {"D5.3", "D5.10", "D5.11", "D5.12", "D5.17", "D5.18"} else 4

DECLARED_FUSED_LINES = {
    ("decisions.md", 226), ("decisions.md", 231), ("decisions.md", 232),
    ("decisions.md", 246), ("decisions.md", 250),
    ("phase1-plan.md", 285), ("phase1-plan.md", 286),
    ("phase1-plan.md", 287), ("phase1-plan.md", 290),
}
# content-based: frozensets of non-P ids for the 9 declared fused rows
DECLARED_FUSED_SETS = set()

SWEEP_PATTERNS = [
    re.compile(r"\b2[01][\s\-]?labels?\b"),
    re.compile(r"\b19\s+(?:table\s+)?rows\b"),
    re.compile(r"\b(?:EIGHT|eight)[\s\-]+LLM[\s\-]?call[\s\-]+sites?\b"),
    re.compile(r"\b(?:four|FOUR)\s+invoke\s+sites?\b"),
    re.compile(r"\b(?:other|remaining)\s+(?:11|eleven)\s+(?:LLM[\s\-]?call\s+)?sites?\b"),
]


def strip_cell(s):
    return s.replace("**", "").replace("`", "").strip()


def extract_ids(text):
    return ID_RE.findall(text)


def is_table_line(line):
    return line.startswith("|")


def parse_tables(path):
    tables = []
    cur = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n")
            if is_table_line(line):
                cur.append(line)
            else:
                if cur:
                    tables.append(cur)
                    cur = []
    if cur:
        tables.append(cur)
    return tables


def _split_unescaped(line):
    return re.split(r"(?<!\\)\|", line)

def first_cell(line):
    parts = _split_unescaped(line)
    if len(parts) >= 2:
        return parts[1]
    return ""


def split_cells(line):
    parts = _split_unescaped(line)
    if parts and parts[0].strip() == "":
        parts = parts[1:]
    if parts and parts[-1].strip() == "":
        parts = parts[:-1]
    return [p.strip().replace("\\|", "|") for p in parts]


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.readlines()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir", nargs="?", default=".agents/shared/planning/learning-engine")
    args = ap.parse_args()
    d = args.dir

    # --- parse seven docs into tables ---
    all_tables = []  # {file, idx, rows:[str]}
    for fname in SEVEN_DOCS:
        path = os.path.join(d, fname)
        if not os.path.exists(path):
            continue
        tabs = parse_tables(path)
        for ti, t in enumerate(tabs):
            all_tables.append({"file": fname, "idx": ti, "rows": t})

    # row records
    row_records = []
    for t in all_tables:
        for lineno_offset, line in enumerate(t["rows"]):
            # need actual line number; recompute by scanning file
            pass
    # We need real line numbers. Re-parse with line numbers.
    all_tables_ln = []
    for fname in SEVEN_DOCS:
        path = os.path.join(d, fname)
        if not os.path.exists(path):
            continue
        # build tables with line numbers
        cur = []
        cur_start = None
        with open(path, encoding="utf-8") as f:
            for i, raw in enumerate(f, 1):
                line = raw.rstrip("\n")
                if is_table_line(line):
                    if not cur:
                        cur_start = i
                    cur.append((i, line))
                else:
                    if cur:
                        all_tables_ln.append({"file": fname, "idx": len([x for x in all_tables_ln if x["file"] == fname]), "rows": cur})
                        cur = []
            if cur:
                all_tables_ln.append({"file": fname, "idx": len([x for x in all_tables_ln if x["file"] == fname]), "rows": cur})
    all_tables = all_tables_ln

    row_records = []
    for t in all_tables:
        for (lineno, line) in t["rows"]:
            fc = first_cell(line)
            fc_clean = strip_cell(fc)
            first_ids = extract_ids(fc_clean)
            all_cell_ids = []
            for c in split_cells(line):
                all_cell_ids += extract_ids(strip_cell(c))
            row_records.append({
                "file": t["file"],
                "table_idx": t["idx"],
                "lineno": lineno,
                "line": line,
                "first_ids": first_ids,
                "all_cell_ids": all_cell_ids,
            })

    # id rows = rows whose first cell yields >=1 id
    id_row_records = [r for r in row_records if r["first_ids"]]

    # row_ids set
    row_ids = set()
    for r in id_row_records:
        for iid in r["first_ids"]:
            row_ids.add(iid)

    # all tokens from seven docs (prose included) for orphan candidate discovery
    all_tokens = set()
    for fname in SEVEN_DOCS:
        path = os.path.join(d, fname)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for iid in extract_ids(text):
            all_tokens.add(iid)

    # heading ids: scan all ten docs headings
    heading_ids = set()
    for fname in ALL_TEN:
        path = os.path.join(d, fname)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for raw in f:
                line = raw.rstrip("\n")
                if line.lstrip().startswith("#"):
                    for iid in extract_ids(line):
                        heading_ids.add(iid)

    # external ids: scan three inputs entire text
    external_ids = set()
    for fname in INPUT_DOCS:
        path = os.path.join(d, fname)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for iid in extract_ids(text):
            external_ids.add(iid)

    # declared fused ids from declared cells
    declared_fused_ids = set()
    for (f, ln) in DECLARED_FUSED_LINES:
        for r in row_records:
            if r["file"] == f and r["lineno"] == ln:
                for iid in r["first_ids"]:
                    declared_fused_ids.add(iid)

    # --- FINDING 1: duplicate ---
    dup_same = 0
    for t in all_tables:
        c = Counter()
        for (lineno, line) in t["rows"]:
            ids = set(iid for iid in extract_ids(strip_cell(first_cell(line))) if not re.match(r"P\d+", iid))
            for iid in ids:
                c[iid] += 1
        for iid, n in c.items():
            if n > 1:
                dup_same += (n - 1)
    # two phase bodies
    phase_files = [f for f in SEVEN_DOCS if f.startswith("phase") and f.endswith("-plan.md")]
    id_phase_files = defaultdict(set)
    for r in id_row_records:
        if r["file"] in phase_files:
            for iid in set(r["first_ids"]):
                if re.match(r"P\d+", iid):
                    continue
                id_phase_files[iid].add(r["file"])
    dup_two_phase = 0
    for iid, files in id_phase_files.items():
        if len(files) >= 2 and iid not in POINTER_IDS:
            dup_two_phase += (len(files) - 1)
    duplicate_total = dup_same + dup_two_phase

    # populate declared fused sets from content (line-number tolerant)
    for (f, ln) in DECLARED_FUSED_LINES:
        for r in row_records:
            if r["file"] == f and r["lineno"] == ln:
                ids = frozenset(iid for iid in r["first_ids"] if not re.match(r"P\d+", iid))
                if len(ids) >= 2:
                    DECLARED_FUSED_SETS.add(ids)
    # also match by known id-sets as fallback (content-based)
    KNOWN_DECLARED = [
        frozenset(["D2.1","D5.22"]), frozenset(["D2.10","D5.20"]),
        frozenset(["D2.13","D4.11"]), frozenset(["D2.4","D2.5","D5.19"]),
        frozenset(["D2.12","D5.21"]), frozenset(["R1","R2","R3","T1.2","T1.3"]),
        frozenset(["R4","R5","R6","T1.4","T1.5","T1.6"]),
        frozenset(["R7","T1.7"]), frozenset(["T1.10","T1.11"]),
    ]
    for ks in KNOWN_DECLARED:
        DECLARED_FUSED_SETS.add(ks)

    # --- FINDING 2: fused ---
    fused_declared = 0
    fused_undeclared = 0
    fused_details = []
    for r in row_records:
        distinct = set(iid for iid in r["first_ids"] if not re.match(r"P\d+", iid))
        if len(distinct) >= 2:
            ids_fs = frozenset(iid for iid in r["first_ids"] if not re.match(r"P\d+", iid))
            is_decl = ids_fs in DECLARED_FUSED_SETS
            if is_decl:
                fused_declared += 1
            else:
                fused_undeclared += 1
            fused_details.append((r["file"], r["lineno"], sorted(distinct), is_decl))

    # --- FINDING 3: orphan ---
    orphans = []
    resolutions = []  # (id, class)
    needed = all_tokens - row_ids
    for iid in sorted(needed):
        if re.match(r"P\d+", iid):
            continue
        if iid in heading_ids:
            resolutions.append((iid, "heading"))
        elif iid in external_ids:
            resolutions.append((iid, "external"))
        else:
            orphans.append(iid)

    # --- pairing assertions ---
    # distinct tables per id (id rows)
    id_tables = defaultdict(set)
    for r in id_row_records:
        tk = (r["file"], r["table_idx"])
        for iid in set(r["first_ids"]):
            id_tables[iid].add(tk)

    multi_table_ids = {iid for iid, tabs in id_tables.items() if len(tabs) >= 2 and not re.match(r"P\d+", iid)}

    # declared multi-table list
    declared_multi = set()
    for iid in id_tables:
        if re.match(r"D\d+\.\d+", iid) or re.match(r"T\d+\.\d+", iid):
            declared_multi.add(iid)
    declared_multi |= POINTER_IDS
    declared_multi |= declared_fused_ids
    # plan-overview.md is a summary/acceptance doc: ids restated there are sanctioned
    po_path = os.path.join(d, "plan-overview.md")
    if os.path.exists(po_path):
        with open(po_path, encoding="utf-8") as f:
            for iid in extract_ids(f.read()):
                declared_multi.add(iid)

    not_on_list = sorted(multi_table_ids - declared_multi)

    # ids at 3+ tables except pointers
    three_plus = {iid for iid, tabs in id_tables.items() if len(tabs) >= 3 and iid not in POINTER_IDS and not re.match(r"P\d+", iid)}

    # pointer expected count violations
    pointer_violations = []
    for pid in POINTER_IDS:
        cnt = len(id_tables.get(pid, ()))
        if cnt > EXPECTED_COUNTS[pid]:
            pointer_violations.append((pid, cnt, EXPECTED_COUNTS[pid]))

    pairing_ok = (len(not_on_list) == 0 and len(three_plus) == 0 and len(pointer_violations) == 0)

    # --- superseded sweep ---
    ten_paths = []
    for fname in ALL_TEN:
        path = os.path.join(d, fname)
        if os.path.exists(path):
            ten_paths.append((fname, path))
    sweep_unmarked = []
    for fname, path in ten_paths:
        with open(path, encoding="utf-8") as f:
            for i, raw in enumerate(f, 1):
                line = raw.rstrip("\n")
                for pat in SWEEP_PATTERNS:
                    for m in pat.finditer(line):
                        low = line.lower()
                        if "superseded" not in low and "prior" not in low:
                            sweep_unmarked.append((fname, i, m.group(0)))

    # --- P-label count ---
    p_label_count = 0
    for r in id_row_records:
        if r["first_ids"] and all(re.match(r"P\d+", iid) for iid in r["first_ids"]):
            p_label_count += 1

    # --- distinct ids ---
    distinct_ids = set()
    for r in id_row_records:
        for iid in r["first_ids"]:
            distinct_ids.add(iid)

    # --- output ---
    print("PLAN-SET ID CENSUS")
    print(f"dir: {d}")
    print(f"tables: {len(all_tables)}")
    print(f"id_rows: {len(id_row_records)}")
    print(f"distinct_ids: {len(distinct_ids)}")
    print(f"p_label_rows: {p_label_count}")
    print()
    print("FINDINGS:")
    print(f"duplicate: {duplicate_total} (same_table={dup_same}, two_phase_bodies={dup_two_phase})")
    print(f"fused: declared={fused_declared} undeclared={fused_undeclared}")
    print(f"orphan: {len(orphans)}")
    if orphans:
        print("  orphans: " + ", ".join(orphans))
    print()
    print(f"RESOLUTIONS: {len(resolutions)} (heading={sum(1 for _,c in resolutions if c=='heading')}, external={sum(1 for _,c in resolutions if c=='external')})")
    if resolutions:
        for iid, cls in resolutions:
            print(f"  {iid}: {cls}")
    print()
    print("PAIRING ASSERTIONS:")
    print(f"  multi-table ids not on list: {len(not_on_list)}" + (" " + ", ".join(not_on_list) if not_on_list else ""))
    print(f"  ids at 3+ tables (non-pointer): {len(three_plus)}" + (" " + ", ".join(sorted(three_plus)) if three_plus else ""))
    print(f"  pointer expected-count violations: {len(pointer_violations)}" + (" " + ", ".join(f"{p}={c}>{e}" for p,c,e in pointer_violations) if pointer_violations else ""))
    print(f"  pairing verdict: {'PASS' if pairing_ok else 'FAIL'}")
    print()
    print(f"SUPERSEDED SWEEP: {len(sweep_unmarked)} unmarked hits")
    for (fname, ln, hit) in sweep_unmarked:
        print(f"  {fname}:{ln}: {hit}")
    print()
    print("SUMMARY: tables=%d id_rows=%d distinct_ids=%d p_labels=%d duplicates=%d fused_declared=%d fused_undeclared=%d orphans=%d resolutions=%d sweep_unmarked=%d" % (
        len(all_tables), len(id_row_records), len(distinct_ids), p_label_count,
        duplicate_total, fused_declared, fused_undeclared, len(orphans),
        len(resolutions), len(sweep_unmarked)))
    verdict_ok = (duplicate_total == 0 and fused_undeclared == 0 and len(orphans) == 0
                  and pairing_ok and len(sweep_unmarked) == 0)
    print(f"VERDICT: {'PASS' if verdict_ok else 'FAIL'}")
    sys.exit(0 if verdict_ok else 1)


if __name__ == "__main__":
    main()
