"""R4 G6b — AC13 band re-measurement, INDEPENDENT, both encoders, 28 corpus texts.

Uses the R4 harness's own render + tokenizer + fixture/corpus loaders.
Reports mean / median / worst / best / fallback count+rate, the margins
against the ratified ceiling (3452 o200k) and the 6905 denominator, and
whether the fallback count or the margin moved vs the R1/R3 measurement.
"""
import importlib.util
import json
import statistics
from pathlib import Path

WT = Path(__file__).resolve().parents[5]
HARNESS = WT / "tests" / "benchmarks" / "measure_tokens.py"
spec = importlib.util.spec_from_file_location("r4_measure_tokens", HARNESS)
mt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mt)

resolved = mt.assert_import_guard(WT, mt._derive_stale_tree_prefixes())
print("import guard resolved =", resolved)
assert resolved.startswith(str(WT) + "/")

matched, rinfo = mt.load_real_set_fixture()
receivers, rsum = mt.load_receivers()
entries, cmeta = mt.load_corpus()
print("fixture sha =", rinfo["sha256"], "rows =", rinfo["row_count"])
print("corpus manifest sha =", cmeta["manifest_sha256"], "entries =", cmeta["entries"])
print("receivers =", rsum["receivers"], "tool_less =", rsum["tool_less"],
      "tool_bearing =", rsum["tool_bearing"], "ambiguous =", rsum["capability_ambiguous"])
print("digest_mismatches =", cmeta["digest_mismatches"], "missing =", cmeta["missing_files"])

with mt.env_state(**{mt.SCOPE_SWITCH: "0", "ENSEMBLE_BLUEPRINT_PROGRESSIVE": "1"}):
    full_text, _ = mt.render_blueprint_block(matched, mt._agent_meta_for({}), None)
print("full block: o200k =", mt.count_text_tokens_o200k(full_text),
      "cl100k =", mt.count_text_tokens(full_text), "chars =", len(full_text),
      "sha =", mt.sha256_text(full_text))

HEADLINE = ["leader", "developer", "developer[v2]", "reviewer", "planner", "architect",
            "tidier", "approver", "giter", "devops", "doc-writer"]


def stats(vals):
    return {"count": len(vals), "mean": round(sum(vals) / len(vals), 3),
            "median": statistics.median(vals), "worst": max(vals), "best": min(vals)}


def measure_role(role):
    meta = mt._agent_meta_for(receivers[role])
    o, c, fb = [], [], 0
    for e in entries:
        with mt.env_state(**{mt.SCOPE_SWITCH: "1", "ENSEMBLE_BLUEPRINT_PROGRESSIVE": "1"}):
            text, _ = mt.render_blueprint_block(matched, meta, user_query=e["text"])
        if text == full_text:
            fb += 1
        o.append(mt.count_text_tokens_o200k(text))
        c.append(mt.count_text_tokens(text))
    return {"o": stats(o), "c": stats(c), "fallback": fb, "rate": fb / len(entries)}


per_role = {r: measure_role(r) for r in HEADLINE if r in receivers and
            receivers[r]["capability"] == "tool_less"}
print("\n=== independent per-corpus stats (11 headline tool-less roles) ===")
for r in HEADLINE:
    if r not in per_role:
        print(" ", r, "capability =", receivers[r]["capability"], "(excluded)"); continue
    d = per_role[r]
    print(f"  {r:16s} o200k mean={d['o']['mean']:>9} median={d['o']['median']:>8} "
          f"worst={d['o']['worst']:>5} best={d['o']['best']:>5} | cl100k mean={d['c']['mean']:>9} "
          f"median={d['c']['median']:>8} worst={d['c']['worst']:>5} best={d['c']['best']:>5} "
          f"| fallback={d['fallback']}/{len(entries)}={d['rate']*100:.2f}%")

ref = per_role["leader"]
print("\n=== AGGREGATE (leader; all eligible roles identical by construction) ===")
print("  o200k:", json.dumps(ref["o"], sort_keys=True))
print("  cl100k:", json.dumps(ref["c"], sort_keys=True))
print("  fallback:", ref["fallback"], "/", len(entries), "rate =", round(ref["rate"] * 100, 4), "%")

CEIL, DENOM = 3452, 6905
mean_o = ref["o"]["mean"]
print("\n=== MARGINS ===")
print(f"  vs ceiling {CEIL} o200k: {CEIL - mean_o:.3f} tokens headroom "
      f"({100*(CEIL-mean_o)/CEIL:.3f}%); mean/ceiling = {100*mean_o/CEIL:.3f}%")
print(f"  vs denominator {DENOM}: reduction = {100*(1-mean_o/DENOM):.3f}% (need >= 50%)")
print(f"  band PASS = {mean_o <= CEIL and ref['rate'] <= 0.20 and 100*(1-mean_o/DENOM) >= 50}")

print("\n=== COMPARE vs developer record (committed phase1a_current + calibration) ===")
snap = WT / ".agents/shared/planning/token-cost-optimization"
dev = json.loads((snap / "phase1a_current_tokens.json").read_text())["blueprint_fallback_rate"]["aggregate"]
cal = json.loads((WT / "tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json").read_text())
for basis, key in (("o200k", "o200k_base"), ("cl100k", "cl100k_base")):
    for stat in ("mean", "median", "worst", "best"):
        measured = ref["o" if basis == "o200k" else "c"][stat]
        recorded = dev[f"scoped_tokens_{key}"][stat]
        print(f"  {basis:6s} {stat:7s}: measured={measured} recorded={recorded} match={measured == recorded}")
print(f"  fallback: measured={ref['fallback']}/{len(entries)} recorded={dev['fallback_count']}/{dev['corpus_size']} calib_pct={cal['band']['fallback_rate_pct']}")
print("  frozen_tau =", cal["frozen_tau"], "| plan reference =", cal["deviation_from_plan_reference_tau"]["plan_reference_tau"])

print("\n=== MOVEMENT vs R1/R3 ===")
R1 = {"o200k_mean": 3314.464, "cl100k_mean": 3293.107, "median_o": 2716.5, "worst_o": 6903,
      "fallback": 4, "rate_pct": 14.29, "margin_tok": 137.536, "margin_pct": 3.984}
print("  R1/R3: o200k mean", R1["o200k_mean"], "| cl100k mean", R1["cl100k_mean"],
      "| fallback", R1["fallback"], "| margin", R1["margin_tok"], "tok =", R1["margin_pct"], "%")
print("  R4   : o200k mean", ref["o"]["mean"], "| cl100k mean", ref["c"]["mean"],
      "| fallback", ref["fallback"], "| margin", round(CEIL - mean_o, 3), "tok =",
      round(100 * (CEIL - mean_o) / CEIL, 3), "%")
print("  DELTA o200k mean =", round(ref["o"]["mean"] - R1["o200k_mean"], 3),
      "| DELTA cl100k mean =", round(ref["c"]["mean"] - R1["cl100k_mean"], 3),
      "| DELTA fallback count =", ref["fallback"] - R1["fallback"],
      "| DELTA margin tok =", round((CEIL - mean_o) - R1["margin_tok"], 3))

print("\n=== ESTIMATOR (R4: byte/1 + estimator block) ===")
from daemon._token_encoder import (_CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN,
                                   encoder_status, estimate_tokens_conservative)
print("  _CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN =", _CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN)
print("  encoder_status =", json.dumps(encoder_status(), sort_keys=True))
max_para_bytes = max(len(para.encode("utf-8"))
                      for row in matched for para in str(row.content).split("\n\n"))
budget = cal["production_budget"]["tokens"]
print("  max fixture paragraph bytes =", max_para_bytes,
      "| rule-8 budget tokens =", budget, "| rule-8 trips =", max_para_bytes > budget)
print("  conservative estimate (bytes/1) of that paragraph =",
      estimate_tokens_conservative("x" * max_para_bytes))
