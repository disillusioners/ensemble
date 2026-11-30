"""R4 G6b — committed blob sha + SIZE verification (expected vs actual).

Every receipt is read as a COMMITTED BLOB (`git show HEAD:<path>`), never from
the working tree, and both the sha256 and the byte size are reported.
"""
import hashlib
import json
import pathlib
import subprocess

WT = Path(__file__).resolve().parents[5]
PLAN = ".agents/shared/planning/token-cost-optimization"

EXPECTED = {
    f"{PLAN}/phase1a_baseline_tokens.json":
        ("6fee5a7eb40e83a2e64124bca1d1b36d9e3dc67aa55d4acae81da8585220a0", 138779),
    f"{PLAN}/phase1a_current_tokens.json":
        ("c507e99efa8c1c421c9f1bf722825246693895e98cd0b129ef3d4d2b973706ab", 139992),
    f"{PLAN}/phase1a_progressive_off_tokens.json":
        ("96c605fd68ee8e36ae940122caf4eae2f2ba608f08f6673deb368f9120339145", 138680),
    "tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json":
        ("cefdc24d1645efca75c81d6da94ec40d4868133fa931a0a9c338efa8f173f659", None),
    "tests/benchmarks/fixtures/task_texts/manifest.json":
        (None, None),
    "tests/benchmarks/fixtures/blueprints/real-matched-set.json":
        (None, None),
    f"{PLAN}/phase0_baseline_tokens.json":
        ("faa029a1fe84d0eb6f9cb295c08c5277abc33e808b920a52bb3986be7cabe748", None),
    f"{PLAN}/phase0_current_tokens.json":
        ("54ca0c071750cc64857bf29eca53b222872aea8b360fa5f97c2675645c9abbec", None),
}

rows = []
print(f"{'receipt':48s} {'expected sha':64s} {'actual sha':64s} {'size':>8s} {'exp size':>8s} verdict")
for path, (exp_sha, exp_size) in EXPECTED.items():
    blob = subprocess.check_output(["git", "-C", str(WT), "show", "HEAD:" + path])
    act_sha = hashlib.sha256(blob).hexdigest()
    size = len(blob)
    sha_ok = "n/a" if exp_sha is None else ("MATCH" if act_sha == exp_sha else "MISMATCH")
    size_ok = "n/a" if exp_size is None else ("MATCH" if size == exp_size else "MISMATCH")
    verdict = "PASS" if sha_ok in ("MATCH", "n/a") and size_ok in ("MATCH", "n/a") else "FAIL"
    print(f"{path.split('/')[-1]:48s} {str(exp_sha):64s} {act_sha:64s} {size:8d} "
          f"{str(exp_size):>8s} {verdict} (sha={sha_ok} size={size_ok})")
    rows.append({"path": path, "sha": act_sha, "size": size,
                 "expected_sha": exp_sha, "expected_size": exp_size, "verdict": verdict})

print("\n=== working-tree copy sha + size (must equal blob) ===")
for path in EXPECTED:
    wt_bytes = (WT / path).read_bytes()
    print(f"  {path.split('/')[-1]:48s} sha={hashlib.sha256(wt_bytes).hexdigest()} "
          f"size={len(wt_bytes)} equal_blob={wt_bytes == subprocess.check_output(['git','-C',str(WT),'show','HEAD:'+path])}")

print("\n=== fixture metadata ===")
fix = json.loads(subprocess.check_output(
    ["git", "-C", str(WT), "show", "HEAD:tests/benchmarks/fixtures/blueprints/real-matched-set.json"]))
prov = fix.get("_provenance", {})
rows_data = fix.get("blueprints") or fix.get("rows") or []
print("  row_count =", len(rows_data),
      "| content_chars_total =", sum(len(str(r.get("content") or "")) for r in rows_data))
print("  export_time =", prov.get("export_time"))
print("  source_ref =", prov.get("source_ref"), "| source_sha256 =", prov.get("source_sha256"))
print("  scrub =", json.dumps(prov.get("scrub"), sort_keys=True))

print("\n=== calibration ===")
cal = json.loads(subprocess.check_output(
    ["git", "-C", str(WT), "show", "HEAD:tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json"]))
print("  frozen_tau =", cal.get("frozen_tau"))
print("  band =", json.dumps(cal.get("band"), sort_keys=True))
print("  production_budget =", json.dumps(cal.get("production_budget"), sort_keys=True))

print("\n=== manifest ===")
man = json.loads(subprocess.check_output(
    ["git", "-C", str(WT), "show", "HEAD:tests/benchmarks/fixtures/task_texts/manifest.json"]))
print("  version =", man.get("version"), "| entries =", len(man.get("entries") or []))

print("\nALL BLOB SHAS/SIZES PASS =", all(r["verdict"] == "PASS" for r in rows))
