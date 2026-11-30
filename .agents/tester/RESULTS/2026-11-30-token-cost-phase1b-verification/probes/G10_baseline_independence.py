"""G10 — baseline compactor-independence: compare three baseline figures sets.

(1) committed phase1b_baseline_tokens.json
(2) fresh --baseline at the tip (compactor present)
(3) fresh --baseline in a /tmp copy whose compactor entrypoints are raising stubs
"""
import json
import pathlib
import tempfile

WT = pathlib.Path(__file__).resolve().parents[5]
OUT = pathlib.Path(tempfile.gettempdir()) / "G10_p1b_out"
SOURCES = {
    "committed receipt": WT / ".agents/shared/planning/token-cost-optimization/phase1b_baseline_tokens.json",
    "fresh tip baseline": OUT / "baseline_tip.json",
    "baseline / compactor CALL stubbed to raise": OUT / "baseline_neutralized.json",
}

docs = {}
for label, path in SOURCES.items():
    docs[label] = json.loads(path.read_text())

print("=== M1 per-family before figures (cl100k_base + o200k_base), CORPUS-RELATIVE ===")
keys = sorted(set().union(*(set(d["M1_per_family_savings"]["per_family"]) for d in docs.values())))
print(f"{'family':16s} {'committed':30s} {'fresh tip':30s} {'compactor stubbed':30s} equal")
for fam in keys:
    cells = []
    for label in SOURCES:
        row = docs[label]["M1_per_family_savings"]["per_family"][fam]
        before = (row.get("before_tokens") or {}).get("tokens") or {}
        cells.append(json.dumps(before, sort_keys=True))
    print(f"{fam:16s} {cells[0]:30s} {cells[1]:30s} {cells[2]:30s} "
          f"{cells[0] == cells[1] == cells[2]}")

print("\n=== corpus_total ===")
for label, doc in docs.items():
    print(f"  {label:42s} {json.dumps(doc['M1_per_family_savings']['corpus_total'], sort_keys=True)}")

print("\n=== estimator / compactor / mode ===")
for label, doc in docs.items():
    print(f"  {label:42s} estimator={json.dumps(doc['estimator'], sort_keys=True)}")
    print(f"  {'':42s} compactor={json.dumps(doc['compactor'], sort_keys=True)}")
    print(f"  {'':42s} mode={doc['mode']}")

print("\n=== equality of the figure-bearing sections ===")
a, b, c = (docs[k] for k in SOURCES)
for section in ("M1_per_family_savings", "M2_worst_case", "corpus", "estimator", "mode"):
    print(f"  {section:26s} committed==tip: {a[section] == b[section]} | "
          f"committed==stubbed: {a[section] == c[section]}")
print("  tree_resolution differs only by tree paths:",
      a["tree_resolution"]["modules"].keys() == b["tree_resolution"]["modules"].keys() ==
      c["tree_resolution"]["modules"].keys())
