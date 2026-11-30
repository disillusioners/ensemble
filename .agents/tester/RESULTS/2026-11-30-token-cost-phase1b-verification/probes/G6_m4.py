"""G6 — Phase 1b acceptance instrument (M4 must-survive + never_worse +
marker correctness + M3 behavioural deltas) using the harness's OWN instrument.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

WT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(WT))

import tests.benchmarks.measure_output_tokens as MH  # noqa: E402
from daemon.tools import _output_compactor as OC  # noqa: E402

EVID = Path(__file__).resolve().parents[1]
EVID.mkdir(parents=True, exist_ok=True)
PROBES = EVID / "probes"
PROBES.mkdir(parents=True, exist_ok=True)

assert str(Path(OC.__file__).resolve()).startswith(str(WT)), OC.__file__
assert str(Path(MH.__file__).resolve()).startswith(str(WT)), MH.__file__

entries, facts = MH.load_corpus()
assert len(entries) == 62, len(entries)

FAMILY_COMMAND = {
    "pytest": "pytest -q tests/",
    "pytest_collect": "pytest --collect-only -q tests/",
    "git_diff": "git diff HEAD",
    "grep": "grep -rn foo .",
    "ls": "ls -la",
    "ls_find": "find . -type f",
}

shapes = ["bash", "proc_logs", "direct"]
violations = []
total_assertions = 0
per_file_results = []
compacted_count = 0
noop_count = 0
marker_wrong = 0
marker_placement_violations = 0
never_worse_violations = 0

for e in entries:
    fid = e["id"]
    fam = e["family"]
    fpath = WT / "tests/benchmarks/fixtures/output_compactor" / e["file"]
    text = fpath.read_text(encoding="utf-8")
    input_lines = text.split("\n")
    markers = MH._extract_markers(fam, text)
    cmd = FAMILY_COMMAND[fam]
    file_result = {"id": fid, "family": fam, "file": e["file"],
                   "input_bytes": len(text), "input_lines": len(input_lines),
                   "markers_in_input": len(markers), "shapes": {}}
    for shape in shapes:
        if shape == "bash":
            out = OC.compact(text, command=cmd)
        elif shape == "proc_logs":
            out = OC.compact(text)
        else:
            out = OC.compact(text, family=fam)
        out_lines = out.split("\n")
        mv = MH.check_markers(markers, out)
        total_assertions += len(markers)
        shape_violations = []
        for v in mv:
            shape_violations.append({"marker": v["missing_marker"], "issue": "MISSING"})
            violations.append({"file": e["file"], "id": fid, "family": fam,
                               "shape": shape, "marker": v["missing_marker"],
                               "issue": "MISSING", "excerpt": out[:300]})
        # marker correctness
        marker_lines = [ln for ln in out_lines if MH.MARKER_RE.match(ln.rstrip("\r"))]
        marker_count = len(marker_lines)
        if len(out) < len(text):
            if marker_count != 1:
                marker_wrong += 1
                shape_violations.append({"marker": "MARKER_COUNT", "issue": f"expected 1 got {marker_count}"})
                violations.append({"file": e["file"], "id": fid, "family": fam, "shape": shape,
                                   "marker": "MARKER_COUNT", "issue": f"expected 1 got {marker_count}",
                                   "excerpt": out[:300]})
            else:
                mm = MH.MARKER_RE.match(marker_lines[0].rstrip("\r"))
                n_in, m_in = int(mm.group(1)), int(mm.group(2))
                # replicate the compactor's line-splitting (trailing empty handled)
                in_lines = text.split("\n")
                in_trailing = len(in_lines) > 1 and in_lines[-1] == ""
                in_body = in_lines[:-1] if in_trailing else in_lines
                N_exp = len(in_body)
                o_lines = out.split("\n")
                o_trailing = len(o_lines) > 1 and o_lines[-1] == ""
                o_body = o_lines[:-1] if o_trailing else o_lines
                M_exp = len(o_body)  # body + marker
                if n_in != N_exp or m_in != M_exp:
                    marker_wrong += 1
                    shape_violations.append({"marker": "MARKER_COUNTS", "issue": f"N/M {n_in}/{m_in} vs {N_exp}/{M_exp}"})
                    violations.append({"file": e["file"], "id": fid, "family": fam, "shape": shape,
                                       "marker": "MARKER_COUNTS", "issue": f"N/M {n_in}/{m_in} vs {N_exp}/{M_exp}",
                                       "excerpt": out[:300]})
                # last NON-empty line must be the marker (a trailing newline splits
                # to a trailing "" which is not content)
                non_empty = [ln for ln in out_lines if ln != ""]
                last_content = non_empty[-1].rstrip("\r") if non_empty else ""
                if last_content != marker_lines[0].rstrip("\r"):
                    marker_placement_violations += 1
                    shape_violations.append({"marker": "MARKER_PLACEMENT", "issue": "marker not last"})
                    violations.append({"file": e["file"], "id": fid, "family": fam, "shape": shape,
                                       "marker": "MARKER_PLACEMENT", "issue": "marker not last",
                                       "excerpt": out[:300]})
        else:
            if marker_count != 0:
                marker_wrong += 1
                shape_violations.append({"marker": "MARKER_SPURIOUS", "issue": f"marker present on no-op ({marker_count})"})
                violations.append({"file": e["file"], "id": fid, "family": fam, "shape": shape,
                                   "marker": "MARKER_SPURIOUS", "issue": f"marker present on no-op ({marker_count})",
                                   "excerpt": out[:300]})
        if len(out) > len(text):
            never_worse_violations += 1
            shape_violations.append({"marker": "NEVER_WORSE", "issue": f"grew {len(text)} -> {len(out)}"})
            violations.append({"file": e["file"], "id": fid, "family": fam, "shape": shape,
                               "marker": "NEVER_WORSE", "issue": f"grew {len(text)} -> {len(out)}",
                               "excerpt": out[:300]})
        is_noop = (out == text)
        if is_noop:
            noop_count += 1
        else:
            compacted_count += 1
        file_result["shapes"][shape] = {
            "output_bytes": len(out), "output_lines": len(out_lines),
            "compacted": not is_noop, "marker_count": marker_count,
            "markers_checked": len(markers), "violations": len(shape_violations),
        }
    per_file_results.append(file_result)

# M3 behavioural delta for >=6 files (one per family)
m3 = []
families_seen = set()
for e in entries:
    fam = e["family"]
    if fam in families_seen:
        continue
    families_seen.add(fam)
    fpath = WT / "tests/benchmarks/fixtures/output_compactor" / e["file"]
    text = fpath.read_text(encoding="utf-8")
    cmd = FAMILY_COMMAND[fam]
    out = OC.compact(text, command=cmd)
    delta = MH.compute_delta(text, out)
    m3.append({
        "file": e["file"], "family": fam, "id": e["id"],
        "input_lines": delta["input_lines"], "output_lines": delta["output_lines"],
        "removed_lines": delta["removed_lines"], "added_lines": delta["added_lines"],
        "removed_kinds": delta["removed_kinds"],
        "kept_lines_verbatim": delta["kept_lines_verbatim"],
        "compacted": out != text,
        "removed_sample": delta["_removed_detail"][:8],
    })
    if len(families_seen) >= 6:
        break

out = {
    "tip": "d09bcac86f18762b4687bbfeb4920491daf7e59b",
    "compactor_file": str(Path(OC.__file__).resolve()),
    "compactor_sha256": hashlib.sha256(Path(OC.__file__).read_bytes()).hexdigest(),
    "corpus_entries": len(entries),
    "families": sorted(set(e["family"] for e in entries)),
    "total_marker_assertions": total_assertions,
    "violations": violations,
    "violation_count": len(violations),
    "M4_pass": len(violations) == 0,
    "never_worse_violations": never_worse_violations,
    "marker_wrong": marker_wrong,
    "marker_placement_violations": marker_placement_violations,
    "compacted_count": compacted_count,
    "noop_count": noop_count,
    "compacted_vs_noop": f"{compacted_count} compacted / {noop_count} no-op",
    "per_file": per_file_results,
    "M3_behavioural_delta": m3,
    "all_pass": len(violations) == 0 and never_worse_violations == 0
                and marker_wrong == 0 and marker_placement_violations == 0,
}
(EVID / "G6_m4.json").write_text(json.dumps(out, indent=2, default=str))
lines = [
    "G6 — Phase 1b acceptance instrument (M4) — using harness _extract_markers + check_markers",
    f"tip=d09bcac86  compactor_sha={out['compactor_sha256']}",
    f"corpus_entries={len(entries)}  families={out['families']}",
    f"total_marker_assertions={total_assertions}",
    f"violations={len(violations)}  M4_pass={out['M4_pass']}",
    f"never_worse_violations={never_worse_violations}",
    f"marker_wrong={marker_wrong}  marker_placement_violations={marker_placement_violations}",
    f"compacted={compacted_count}  noop={noop_count}",
    f"all_pass={out['all_pass']}",
]
if violations:
    for v in violations[:15]:
        lines.append(f"  VIOLATION file={v['file']} shape={v['shape']} marker={v['marker']!r} issue={v['issue']}")
        lines.append(f"    excerpt={v['excerpt'][:160]!r}")
lines.append("M3 behavioural delta (one per family):")
for m in m3:
    lines.append(f"  {m['family']}: {m['file']} in={m['input_lines']} out={m['output_lines']} removed={m['removed_lines']} added={m['added_lines']} kinds={m['removed_kinds']} kept_subset={m['kept_lines_verbatim']} compacted={m['compacted']}")
    if m["removed_sample"]:
        lines.append(f"    removed_sample={[r['line'][:60] for r in m['removed_sample'][:4]]}")
(EVID / "G6_m4.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
