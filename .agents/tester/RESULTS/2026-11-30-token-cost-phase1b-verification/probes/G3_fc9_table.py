"""G3 — FC9 growth table: BASE bc5465541 vs HEAD d09bcac86 + within-tree HEAD baseline->current."""
import pathlib
import re

EVID = pathlib.Path(__file__).resolve().parents[1]


def schemas(name):
    text = (EVID / name).read_text()
    m = re.search(r"schema tokens per role:\n((?:\s+\w+\s+\d+\n)+)", text)
    return {k: int(v) for k, v in re.findall(r"(\S+)\s+(\d+)", m.group(1))}


base = schemas("G3_BASE_current.txt")
head = schemas("G3_HEAD_current.txt")
wtbase = schemas("G3_HEAD_baseline.txt")
print("BASE schemas:", base)
print("HEAD schemas:", head)
print("HEAD within-tree baseline:", wtbase)


def fc9(b, c):
    g = c - b
    allowed = max(10000, 0.25 * b)
    pct = g / b if b else 0
    return g, round(pct, 6), allowed, g <= allowed and pct <= 0.25


print()
print("=== G3 FC9 TABLE — BASE vs HEAD + within-tree (HEAD) ===")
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
print("leader growth =", head["leader"] - base["leader"], "tok (expected 0)")
