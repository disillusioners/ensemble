"""R4 G6b — FC9 table (BASE vs HEAD + within-tree) and AC10 re-check."""
import hashlib
import json
import pathlib
import re
import subprocess

WT = Path(__file__).resolve().parents[5]
EVID = WT / ".agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification"
PLAN = ".agents/shared/planning/token-cost-optimization"


def schemas(log_name):
    text = (EVID / log_name).read_text()
    m = re.search(r"schema tokens per role:\n((?:\s+\w+\s+\d+\n)+)", text)
    return {k: int(v) for k, v in re.findall(r"(\S+)\s+(\d+)", m.group(1))}


base = schemas("R4_G6b_FC9_base_current.txt")
head = schemas("R4_G6b_harness_current.txt")
wtbase = schemas("R4_G6b_harness_baseline.txt")
p0base = json.loads(pathlib.Path(
    str(Path(tempfile.gettempdir()) / "tc-p1a-r4-base-run" / ".agents" / "shared" / "planning" / "token-cost-optimization" / "phase0_current_tokens.json")
).read_text())["schema_tokens_per_role"]
cur = json.loads((WT / PLAN / "phase1a_current_tokens.json").read_text())["schema_tokens_per_role"]

print("BASE leg schemas:", base, "| cross-check regenerated base receipt:", base == p0base)
print("HEAD leg schemas:", head, "| cross-check committed 1a receipt:", head == cur)
print("HEAD within-tree --baseline (all switches OFF):", wtbase)


def fc9(b, c):
    growth = c - b
    allowed = max(10000, 0.25 * b)
    pct = growth / b if b else 0
    return growth, round(pct, 6), allowed, growth <= allowed and pct <= 0.25


print()
print("=== R4 G3 FC9 TABLE (BASE vs HEAD + within-tree) ===")
print("{:<12s} {:>7s} {:>7s} {:>8s} {:>9s} {:>9s} {:>5s} | {:>8s} {:>8s} {:>8s} {:>9s} {:>5s}".format(
    "role", "BASE", "HEAD", "growth", "pct", "allowed", "PASS",
    "WT-base", "WT-cur", "growth", "pct", "PASS"))
ok_all = True
for r in ("leader", "developer", "reviewer", "tester"):
    g, p, a, ok = fc9(base[r], head[r])
    g2, p2, a2, ok2 = fc9(wtbase[r], head[r])
    ok_all &= ok and ok2
    print("{:<12s} {:7d} {:7d} {:8d} {:8.4%} {:9.0f} {:>5s} | {:8d} {:8d} {:8d} {:8.4%} {:>5s}".format(
        r, base[r], head[r], g, p, a, str(ok), wtbase[r], head[r], g2, p2, str(ok2)))
print("roles reported by harness:", sorted(base.keys()))
print("ALL PASS =", ok_all)

print()
print("=== AC10 re-check ===")
base_harness = subprocess.check_output(
    ["git", "-C", str(WT), "show", "10f4a0261:tests/benchmarks/measure_tokens.py"])
print("base harness sha @10f4a0261 =", hashlib.sha256(base_harness).hexdigest(),
      "| expected a6814a58fbfd9a00157b75f24bee0ebacc064461d40a23b053654385e2543e68")
pin = json.loads((WT / PLAN / "phase1a_current_tokens.json").read_text())["blueprint_synthetic_pin"]
print("synthetic pin (committed snapshot):", json.dumps(pin, sort_keys=True))
stdout_pin = [ln for ln in (EVID / "R4_G6b_harness_current.txt").read_text().splitlines()
              if "synthetic" in ln]
print("synthetic pin (R4 stdout):", stdout_pin)
need = {"blueprint_per_role", "blueprint_real_set_per_role", "blueprint_fallback_rate"}
for fn in ("phase1a_baseline_tokens.json", "phase1a_current_tokens.json",
           "phase1a_progressive_off_tokens.json", "phase0_baseline_tokens.json",
           "phase0_current_tokens.json"):
    s = json.loads((WT / PLAN / fn).read_text())
    print(fn, "present=", sorted(need & set(s)), "missing=", sorted(need - set(s)))
for fn in ("phase0_baseline_tokens.json", "phase0_current_tokens.json"):
    rel = PLAN + "/" + fn
    b = json.loads(subprocess.check_output(["git", "-C", str(WT), "show", "10f4a0261:" + rel]))
    h = json.loads(subprocess.check_output(["git", "-C", str(WT), "show", "HEAD:" + rel]))
    print(fn, "BASE keys=", sorted(b.keys()), "HEAD keys=", sorted(h.keys()),
          "IDENTICAL=", sorted(b.keys()) == sorted(h.keys()))
