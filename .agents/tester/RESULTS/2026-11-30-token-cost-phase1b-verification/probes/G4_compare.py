#!/usr/bin/env python3
"""G4_compare.py — Phase 1b GATE G4, items 3 + 4: merge HEAD/BASE OFF-identity
legs and emit the 62x3 comparison verdicts + the marker/raw-presence census."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--head", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    H = json.loads(Path(args.head).read_text(encoding="utf-8"))
    B = json.loads(Path(args.base).read_text(encoding="utf-8"))
    hrows = {r["id"]: r for r in H["rows"]}
    brows = {r["id"]: r for r in B["rows"]}
    assert len(hrows) == 62 and len(brows) == 62, f"corpus size mismatch {len(hrows)}/{len(brows)}"

    mismatches = []
    comparisons = 0
    marker_failures = []
    raw_presence_c = []
    raw_presence_ab_fail = []
    rows = []
    for fid in sorted(hrows):
        h, b = hrows[fid], brows[fid]
        pairs = {
            "shape_a_bash_seam": (h["shape_a_bash_seam_sha256"], b["shape_a_bash_seam_sha256"]),
            "shape_b_proc_seam": (h["shape_b_proc_seam_sha256"], b["shape_b_proc_seam_sha256"]),
            "shape_c_direct_vs_raw": (h["shape_c_direct_sha256"], h["raw_sha256"]),
        }
        row = {
            "id": fid,
            "family": h["family"],
            "file": h["file"],
            "raw_chars": h.get("raw_chars"),
        }
        ok_all = True
        for shape, (head_sha, ref_sha) in pairs.items():
            comparisons += 1
            ok = head_sha == ref_sha
            ok_all = ok_all and ok
            row[shape] = {"head_sha256": head_sha, "reference_sha256": ref_sha, "identical": ok}
            if not ok:
                mismatches.append({"id": fid, "family": h["family"], "file": h["file"], "shape": shape,
                                   "head": head_sha, "reference": ref_sha})
        for shape in ("shape_a_marker", "shape_b_marker", "shape_c_marker"):
            if h[shape]:
                marker_failures.append({"id": fid, "file": h["file"], "shape": shape})
        if not h["shape_c_equals_input"]:
            raw_presence_c.append({"id": fid, "file": h["file"]})
        for shape in ("shape_a_all_lines_present", "shape_b_all_lines_present"):
            if not h[shape]:
                raw_presence_ab_fail.append({"id": fid, "file": h["file"], "shape": shape})
        row["verdict"] = "PASS" if ok_all else "FAIL"
        rows.append(row)

    payload = {
        "probe": "G4_compare",
        "head_tree": H["tree"],
        "head_sha": H["tree_head"],
        "base_tree": B["tree"],
        "base_sha": B["tree_head"],
        "comparisons": comparisons,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "marker_absent_check": {
            "files_with_marker_on_off_path": len(marker_failures),
            "detail": marker_failures,
            "verdict": "PASS" if not marker_failures else "FAIL",
        },
        "raw_presence_check": {
            "shape_c_equals_input_count": 62 - len(raw_presence_c),
            "shape_c_not_equal_input": raw_presence_c,
            "verdict": "PASS" if not raw_presence_c else "FAIL",
            "shape_a_or_b_tail_net_fired_count": len(raw_presence_ab_fail),
            "shape_a_or_b_tail_net_fired_files": raw_presence_ab_fail,
            "note": "shape (c) with the switch OFF must be the INPUT ITSELF (every line present). "
            "shapes (a)/(b) hand the OFF-path result to Phase 0's UNCONDITIONAL head+tail net, "
            "which may positionally drop lines — TODAY'S behaviour, identical on both trees "
            "(the byte-identity is the proof of identical dropped lines).",
        },
        "verdict": "PASS" if not mismatches else "FAIL",
        "rows": rows,
    }
    Path(args.out).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"comparisons       : {comparisons} (62 files x 3 shapes)")
    print(f"mismatches        : {len(mismatches)}")
    print(f"marker-on-OFF     : {len(marker_failures)} -> {payload['marker_absent_check']['verdict']}")
    print(f"raw presence (c)  : {62 - len(raw_presence_c)}/62 equal to input -> {payload['raw_presence_check']['verdict']}")
    print(f"tail-net fired a/b: {len(raw_presence_ab_fail)} files (Phase-0 positional net, identical both trees)")
    print(f"GATE VERDICT      : {payload['verdict']}")
    print(f"wrote {args.out}")
    print(f"probe sha256: {hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()}")
    return 0 if payload["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
