"""G11 — INDEPENDENT per-family table (both token bases), corpus-relative.

Reads a fresh --current snapshot plus the full per-file M3 delta JSON, computes
before/after/% saved and the worst case from the raw token counts, and compares
against the developer's recorded figures. EVERY figure is CORPUS-RELATIVE
(plan §1.5) — no fleet-level claim.
"""
import json
import pathlib
import tempfile

OUT = pathlib.Path(tempfile.gettempdir()) / "G10_p1b_out"
snap = json.loads((OUT / "current_1.json").read_text())
deltas = json.loads((OUT / "deltas.json").read_text())

CAVEAT = "CORPUS-RELATIVE (plan §1.5) — 62 git-resident test-runner files, NOT a fleet-level claim"
print("CAVEAT:", CAVEAT)
print("estimator:", json.dumps(snap["estimator"], sort_keys=True))

# Developer figures from the commission (o200k before/after/% and cl100k %).
DEV = {
    "pytest_collect": (94051, 38307, 59.27, 59.34),
    "git_diff":       (55243, 53056, 3.96, 3.91),
    "pytest":         (99343, 96034, 3.33, 3.37),
    "grep":           (168667, 168667, 0.00, 0.00),
    "ls_find":        (13107, 13107, 0.00, 0.00),
    "ls":             (1531, 1531, 0.00, 0.00),
}
DEV_TOTAL = (431942, 370702, 14.18, 14.07)

per = snap["M1_per_family_savings"]["per_family"]
FAMS = sorted(per, key=lambda f: -per[f]["before_tokens"]["tokens"]["o200k_base"])

print()
print("=== INDEPENDENT PER-FAMILY TABLE —", CAVEAT, "===")
print("{:<16s} {:>10s} {:>10s} {:>8s} {:>10s} {:>10s} {:>8s} | {:>10s} {:>10s} {:>8s}".format(
    "family", "o200k bef", "o200k aft", "%saved", "cl100k bef", "cl100k aft", "%saved",
    "dev o200k", "delta", "%delta"))
for fam in FAMS:
    row = per[fam]
    b, a = row["before_tokens"]["tokens"], row["after_tokens"]["tokens"]
    ob, oa = b["o200k_base"], a["o200k_base"]
    cb, ca = b["cl100k_base"], a["cl100k_base"]
    opct = round(100 * (ob - oa) / ob, 4) if ob else 0.0
    cpct = round(100 * (cb - ca) / cb, 4) if cb else 0.0
    dob, doa, dop, dcp = DEV[fam]
    print("{:<16s} {:10d} {:10d} {:8.4f} {:10d} {:10d} {:8.4f} | {:>10s} {:10d} {:8.4f}".format(
        fam, ob, oa, opct, cb, ca, cpct,
        f"{dob}->{doa}", ob - dob, round(opct - dop, 4)))
    assert (ob, oa) == (dob, doa), f"developer o200k figure differs for {fam}"
    assert abs(opct - dop) < 0.005, f"developer o200k pct differs for {fam}"
    assert abs(cpct - dcp) < 0.005, f"developer cl100k pct differs for {fam}"

tot = snap["M1_per_family_savings"]["corpus_total"]
tb, ta = tot["before_tokens"]["tokens"], tot["after_tokens"]["tokens"]
topct = 100 * (tb["o200k_base"] - ta["o200k_base"]) / tb["o200k_base"]
tcpct = 100 * (tb["cl100k_base"] - ta["cl100k_base"]) / tb["cl100k_base"]
print("{:<16s} {:10d} {:10d} {:8.4f} {:10d} {:10d} {:8.4f} | {:>10s}".format(
    "TOTAL", tb["o200k_base"], ta["o200k_base"], topct,
    tb["cl100k_base"], ta["cl100k_base"], tcpct,
    f"{DEV_TOTAL[0]}->{DEV_TOTAL[1]}"))
print("TOTAL delta vs developer: o200k before/after =",
      tb["o200k_base"] - DEV_TOTAL[0], ta["o200k_base"] - DEV_TOTAL[1],
      "| cl100k pct delta =", round(tcpct - DEV_TOTAL[3], 4))
print("sum of per-family before/after == corpus_total:",
      sum(per[f]["before_tokens"]["tokens"]["o200k_base"] for f in FAMS) == tb["o200k_base"],
      sum(per[f]["after_tokens"]["tokens"]["o200k_base"] for f in FAMS) == ta["o200k_base"])

print()
print("=== M2 WORST CASE per family (largest committed file) —", CAVEAT, "===")
grew = []
for fam in FAMS:
    wc = per[fam]["worst_case"]
    wb, wa = wc["before_tokens"]["tokens"], wc["after_tokens"]["tokens"]
    delta_o = wa["o200k_base"] - wb["o200k_base"]
    delta_c = wa["cl100k_base"] - wb["cl100k_base"]
    print(f"  {fam:16s} {wc['file']:52s} o200k {wb['o200k_base']:7d}->{wa['o200k_base']:7d} "
          f"({delta_o:+d})  cl100k {wb['cl100k_base']:7d}->{wa['cl100k_base']:7d} ({delta_c:+d})")
    if delta_o > 0 or delta_c > 0:
        grew.append(fam)
print("  worst cases that GREW =", grew or "NONE")

print()
print("=== COMPACTED / NO-OP SPLIT —", CAVEAT, "===")
rows = deltas["per_file"]
changed = [r for r in rows if r.get("removed_lines", 0) > 0 or r.get("added_lines", 0) > 0]
noop = [r for r in rows if r not in changed]
print("  per_file rows =", len(rows), "| changed (compacted) =", len(changed),
      "| byte-identical no-ops =", len(noop))
print("  harness global_on files_compacted =",
      snap["M4_M5_M6_switch_states"]["states"]["global_on"]["files_compacted"], "/",
      snap["M4_M5_M6_switch_states"]["states"]["global_on"]["files"])
print("  per-family changed counts:",
      json.dumps({f: sum(1 for r in changed if r["family"] == f) for f in FAMS}, sort_keys=True))
print("  all changed rows kept_lines_verbatim =", all(r.get("kept_lines_verbatim") for r in changed))
print("  M4/M5/M6 passed =", snap["M4_M5_M6_switch_states"]["passed"],
      "violations =", len(snap["M4_M5_M6_switch_states"]["violations"]),
      "states =", len(snap["M4_M5_M6_switch_states"]["states"]))
