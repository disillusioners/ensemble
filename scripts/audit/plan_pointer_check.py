#!/usr/bin/env python3
"""Pointer-integrity gate for the learning-engine plan set (T5.16 / G5.28).

Extracts every (file, line, quote) triple from architecture-recommendation.md
Section 5.1's landing table and asserts the cited line contains the quote.

Usage: plan_pointer_check.py [PLAN_SET_DIR]
Default PLAN_SET_DIR = .agents/shared/planning/learning-engine

Exit 0 iff all pointers hold (containment, normalized) and no genuine
wrong-row case is detected. Ambiguities are printed (informational).
"""
import os
import re
import sys

ID_RE = re.compile(
    r"AMD-\d+|D\.?\d+(?:\.\d+)?[a-z]?|T\d+\.\d+|G\d+\.\d+"
    r"|R\d+(?:\.\d+)?|AC\d+|E\d+(?:\.\d+)?|C\d+|P\d+"
)

POINTER_RE = re.compile(
    r'(?P<file>[\w.\-]+\.md):(?P<line>\d+)[\s\)\x60]*—\s*"(?P<quote>[^"]*)"'
)

META_GATE_IDS = {"G5.27", "G5.28", "T5.15", "T5.16"}


def normalize(s):
    return s.replace("**", "").replace("__", "").replace("`", "")


def extract_ids(s):
    return set(ID_RE.findall(s or ""))


def is_table_row(line):
    s = line.strip()
    return s.startswith("|") and not re.match(r"^\|\s*-", s)


def first_cell(line):
    parts = line.strip().split("|")
    if len(parts) < 2:
        return ""
    return parts[1].strip().replace("**", "").replace("`", "").strip()


def strip_md(s):
    return s.replace("**", "").replace("`", "").strip()


def find_section(lines, start_pat, end_pat):
    start = None
    for i, l in enumerate(lines):
        if start is None and re.search(start_pat, l):
            start = i
        elif start is not None and re.search(end_pat, l):
            return start, i
    if start is None:
        return None, None
    return start, len(lines)


def is_meta_candidate(line):
    if not is_table_row(line):
        # pointer-example meta-mention in prose
        return bool(re.search(r"[\w.\-]+\.md:\d+\s*—", line))
    fc = first_cell(line)
    if re.match(r"AMD-\d+", fc):
        return True
    if fc in META_GATE_IDS:
        return True
    if re.search(r"[\w.\-]+\.md:\d+\s*—", line):
        return True
    return False


def parse_pointers(plan_dir):
    arch_path = os.path.join(plan_dir, "architecture-recommendation.md")
    with open(arch_path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    s, e = find_section(lines, r"###\s*5\.1", r"###\s*5\.2")
    if s is None:
        print("ERROR: could not find section 5.1", file=sys.stderr)
        sys.exit(2)
    records = []
    for line in lines[s + 1 : e]:
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().split("|")]
        if len(cells) < 4:
            continue
        amd = strip_md(cells[1])
        if not amd or re.match(r"^-+$", amd) or amd.lower() == "amd":
            continue
        lands_in = cells[2]
        body_text = cells[3]
        allowed = extract_ids(lands_in)
        for m in POINTER_RE.finditer(body_text):
            records.append(
                {
                    "amd": amd,
                    "file": m.group("file"),
                    "line": int(m.group("line")),
                    "quote": m.group("quote"),
                    "allowed": allowed,
                }
            )
    return records


def main():
    plan_dir = sys.argv[1] if len(sys.argv) > 1 else ".agents/shared/planning/learning-engine"
    plan_dir = os.path.abspath(plan_dir)

    records = parse_pointers(plan_dir)
    total = len(records)

    # Full extracted list
    print("Extracted pointers:")
    for rec in records:
        print(f"  {rec['file']}:{rec['line']} — {rec['quote']}")
    print()

    hold = 0
    fail = 0
    unresolved = False

    for rec in records:
        f = rec["file"]
        ln = rec["line"]
        q = rec["quote"]
        full = os.path.join(plan_dir, f)

        # missing file
        if not os.path.isfile(full):
            fail += 1
            print(f"FAIL: {f}:{ln} :: {q!r}")
            print(f"  reason: missing file")
            continue
        with open(full, encoding="utf-8") as fh:
            flines = fh.read().splitlines()
        # out of range
        if ln < 1 or ln > len(flines):
            fail += 1
            print(f"FAIL: {f}:{ln} :: {q!r}")
            print(f"  reason: out-of-range line (file has {len(flines)} lines)")
            continue
        cited = flines[ln - 1]

        norm_q = normalize(q)
        norm_cited = normalize(cited)
        raw_contains = q in cited
        norm_contains = norm_q in norm_cited

        if not norm_contains:
            fail += 1
            print(f"FAIL: {f}:{ln} :: {q!r}")
            print(f"  cited line first 60: {cited[:60]!r}")
            print(f"  reason: quote not found (even normalized)")
            continue

        if not raw_contains and norm_contains:
            print(f"ADVISORY (emphasis-only): {f}:{ln} :: {q!r}")
            print(f"  raw quote not found; normalized form found on the cited line.")

        # ambiguity handling
        candidates = [i + 1 for i, l in enumerate(flines) if normalize(q) in normalize(l)]
        # meta-mention exclusion
        non_meta_candidates = [c for c in candidates if not is_meta_candidate(flines[c - 1])]

        # resolution: candidates carrying a lands-in id (excluding meta)
        resolved = []
        for c in non_meta_candidates:
            cl = flines[c - 1]
            if is_table_row(cl):
                fc = first_cell(cl)
                fc_ids = extract_ids(fc)
                if fc_ids & rec["allowed"]:
                    resolved.append(c)

        # preference: if quote is an id, prefer candidates whose first cell carries it
        quote_ids = extract_ids(q)
        if quote_ids and len(resolved) > 1:
            preferred = [c for c in resolved if extract_ids(first_cell(flines[c - 1])) & quote_ids]
            if len(preferred) == 1:
                resolved = preferred

        ambig_unresolved = False
        if len(candidates) > 1:
            print(
                f"AMBIGUITY: quote={q!r} candidates={candidates} "
                f"resolution={resolved if resolved else 'UNRESOLVED'}"
            )
            if len(resolved) != 1:
                ambig_unresolved = True

        # genuine wrong-row case: cited is id-bearing row whose first-cell id
        # is NOT in allowed, AND another (non-meta) candidate carries an allowed id
        wrong_row = False
        if is_table_row(cited):
            cited_ids = extract_ids(first_cell(cited))
            # genuine wrong-row only when the cited row is a TASK row (T*)
            # that is not the definition, and a qualifying candidate exists
            cited_is_task = any(i.startswith("T") for i in cited_ids)
            if cited_is_task and cited_ids and not (cited_ids & rec["allowed"]):
                if resolved and ln not in resolved:
                    wrong_row = True

        if wrong_row:
            fail += 1
            print(f"FAIL: {f}:{ln} :: {q!r}")
            print(f"  cited line first 60: {cited[:60]!r}")
            print(f"  reason: wrong-row (cited id {sorted(cited_ids)} not in lands-in {sorted(rec['allowed'])}; resolved to {resolved})")
            continue

        if ambig_unresolved:
            # informational only; does not fail the pointer (HOLD)
            pass

        hold += 1

    print(f"{total} total / {hold} hold / {fail} FAIL")
    if total == 0:
        sys.exit(1)
    sys.exit(0 if fail == 0 else 1)


if __name__ == "__main__":
    main()
