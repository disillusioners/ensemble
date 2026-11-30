"""R3 AC10 re-check: synthetic pin, sibling keys, phase0 shape."""
import json
import pathlib
import subprocess

WT = pathlib.Path("/home/nea/ensemble-src-wt-tc-p1a")
EVID = WT / ".agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification"
p = WT / ".agents/shared/planning/token-cost-optimization"

d = json.loads((p / "phase1a_current_tokens.json").read_text())
print("-- synthetic pin from committed HEAD snapshot --")
print(json.dumps(d["blueprint_synthetic_pin"], sort_keys=True))
print("-- harness stdout pin lines (R3 current) --")
t = (EVID / "R3_G6b_harness_current.txt").read_text()
print("\n".join(line for line in t.splitlines() if "synthetic" in line))

print("-- sibling keys --")
need = {"blueprint_per_role", "blueprint_real_set_per_role", "blueprint_fallback_rate"}
for fn in ("phase1a_baseline_tokens.json", "phase1a_current_tokens.json",
           "phase1a_progressive_off_tokens.json", "phase0_baseline_tokens.json",
           "phase0_current_tokens.json"):
    s = json.loads((p / fn).read_text())
    print(fn, "present=", sorted(need & set(s)), "missing=", sorted(need - set(s)))

print("-- phase0 top-level key sets BASE vs HEAD --")
for fn in ("phase0_baseline_tokens.json", "phase0_current_tokens.json"):
    rel = ".agents/shared/planning/token-cost-optimization/" + fn
    b = json.loads(subprocess.check_output(["git", "-C", str(WT), "show", "10f4a0261:" + rel]))
    h = json.loads(subprocess.check_output(["git", "-C", str(WT), "show", "HEAD:" + rel]))
    print(fn, "BASE=", sorted(b.keys()), "HEAD=", sorted(h.keys()),
          "IDENTICAL=", sorted(b.keys()) == sorted(h.keys()))
