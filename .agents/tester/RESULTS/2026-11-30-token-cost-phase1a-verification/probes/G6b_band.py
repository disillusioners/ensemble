"""G6b AC13 independent re-measurement probe.

Uses the harness's OWN render + tokenizer + fixture/corpus loaders; does NOT
read the developer's recorded aggregate numbers except for the final compare.
Run with PYTHONPATH=<WT> and CWD=<WT> under the env fence.
"""
import importlib.util
import json
import statistics
import sys
from pathlib import Path

WT = Path("/home/nea/ensemble-src-wt-tc-p1a").resolve()
HARNESS = WT / "tests" / "benchmarks" / "measure_tokens.py"
spec = importlib.util.spec_from_file_location("g6b_measure_tokens", HARNESS)
mt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mt)

resolved = mt.assert_import_guard(WT, mt.STALE_TREE_PREFIXES)
print("resolved_context_messages =", resolved)
assert resolved.startswith(str(WT) + "/"), resolved

matched, rinfo = mt.load_real_set_fixture()
receivers, rsum = mt.load_receivers()
entries, cmeta = mt.load_corpus()
print("fixture sha =", rinfo["sha256"], "rows =", rinfo["row_count"])
print("corpus manifest sha =", cmeta["manifest_sha256"], "entries =", cmeta["entries"])
print("receivers =", rsum["receivers"], "tool_less =", rsum["tool_less"],
      "tool_bearing =", rsum["tool_bearing"], "ambiguous =", rsum["capability_ambiguous"])
print("digest_mismatches =", cmeta["digest_mismatches"], "missing =", cmeta["missing_files"])

# Full-verbatim reference (scope OFF, progressive ON) — query independent.
with mt.env_state(**{mt.SCOPE_SWITCH: "0", "ENSEMBLE_BLUEPRINT_PROGRESSIVE": "1"}):
    full_text, kw = mt.render_blueprint_block(matched, mt._agent_meta_for({}), None)
full_o = mt.count_text_tokens_o200k(full_text)
full_c = mt.count_text_tokens(full_text)
print(f"full_block: o200k={full_o} cl100k={full_c} chars={len(full_text)} sha={mt.sha256_text(full_text)}")

HEADLINE = ["leader", "developer", "developer[v2]", "reviewer", "planner", "architect",
            "tidier", "approver", "giter", "devops", "doc-writer"]
COMPACT = ["explorer", "tester", "wanderer"]

# Independent per-corpus-text measurement for a representative tool-less role,
# plus role-invariance check across all eligible (tool_less) roles.
def stats(vals):
    return {"count": len(vals), "mean": round(sum(vals) / len(vals), 3),
            "median": statistics.median(vals), "worst": max(vals), "best": min(vals)}

def measure_role(role):
    meta = mt._agent_meta_for(receivers[role])
    o_vals, c_vals, fb = [], [], 0
    for e in entries:
        with mt.env_state(**{mt.SCOPE_SWITCH: "1", "ENSEMBLE_BLUEPRINT_PROGRESSIVE": "1"}):
            text, accepted = mt.render_blueprint_block(matched, meta, user_query=e["text"])
        if text == full_text:
            fb += 1
        o_vals.append(mt.count_text_tokens_o200k(text))
        c_vals.append(mt.count_text_tokens(text))
    return {"o": stats(o_vals), "c": stats(c_vals), "fallback": fb, "rate": fb / len(entries)}

per_role_ind = {r: measure_role(r) for r in HEADLINE if r in receivers and
                receivers[r]["capability"] == "tool_less"}
print("\n=== INDEPENDENT per-corpus stats (11 headline tool-less roles) ===")
for r in HEADLINE:
    if r in per_role_ind:
        d = per_role_ind[r]
        print(f"  {r:16s} o200k mean={d['o']['mean']:>9} median={d['o']['median']:>8} worst={d['o']['worst']:>5} "
              f"| cl100k mean={d['c']['mean']:>9} median={d['c']['median']:>8} worst={d['c']['worst']:>5} "
              f"| fallback={d['fallback']}/{len(entries)}={d['rate']*100:.2f}%")
    elif r in receivers:
        print(f"  {r:16s} capability={receivers[r]['capability']} (not tool-less — excluded from band)")

ref = per_role_ind["leader"]
print("\n=== AGGREGATE (leader; all eligible roles identical by construction) ===")
print("  o200k:", json.dumps(ref["o"], sort_keys=True))
print("  cl100k:", json.dumps(ref["c"], sort_keys=True))
print("  fallback_count =", ref["fallback"], "rate =", ref["rate"],
      f"({ref['rate']*100:.4f}%)")
print("  band: mean <= 3452 o200k ->", ref["o"]["mean"] <= 3452,
      "| reduction vs 6905 =", round(100*(1-ref["o"]["mean"]/6905), 3), "% (>=50 ->",
      100*(1-ref["o"]["mean"]/6905) >= 50, ") | fallback <= 20% ->", ref["rate"] <= 0.20)

# Single-query per-role figures (scope_off -> scope_on) straight from the
# harness render path, for the developer-recorded 11-role table.
with mt.env_state(**{mt.SCOPE_SWITCH: "1", "ENSEMBLE_BLUEPRINT_PROGRESSIVE": "1"}):
    q = mt._default_scope_query()[0]
print("\n=== SINGLE-QUERY per-role (scope_off -> scope_on; default corpus[0] query) ===")
for r in HEADLINE + COMPACT:
    if r not in receivers:
        print(f"  {r:16s} MISSING"); continue
    info = receivers[r]
    meta = mt._agent_meta_for(info)
    with mt.env_state(**{mt.SCOPE_SWITCH: "0", "ENSEMBLE_BLUEPRINT_PROGRESSIVE": "1"}):
        off, _ = mt.render_blueprint_block(matched, meta, None)
    with mt.env_state(**{mt.SCOPE_SWITCH: "1", "ENSEMBLE_BLUEPRINT_PROGRESSIVE": "1"}):
        on, _ = mt.render_blueprint_block(matched, meta, user_query=q)
    print(f"  {r:16s} {info['capability']:20s} off(o/c)={mt.count_text_tokens_o200k(off)}/{mt.count_text_tokens(off)}"
          f" -> on(o/c)={mt.count_text_tokens_o200k(on)}/{mt.count_text_tokens(on)}"
          f" delta_o={mt.count_text_tokens_o200k(on)-mt.count_text_tokens_o200k(off):+d}")

print("\n=== COMPACT roles vs committed snapshots ===")
snap_dir = WT / ".agents/shared/planning/token-cost-optimization"
for fn in ("phase1a_baseline_tokens.json", "phase1a_current_tokens.json", "phase1a_progressive_off_tokens.json"):
    d = json.loads((snap_dir / fn).read_text())
    print(" ", fn)
    for r in COMPACT:
        row = d["blueprint_real_set_per_role"][r]
        print(f"    {r:10s} scope_off o/c={row['scope_off']['o200k_base']['tokens']}/{row['scope_off']['cl100k_base']['tokens']}"
              f" scope_on o/c={row['scope_on']['o200k_base']['tokens']}/{row['scope_on']['cl100k_base']['tokens']}"
              f" equal={row['scope_on_equals_scope_off']}")
p0 = json.loads((snap_dir / "phase0_current_tokens.json").read_text())
print("  phase0_current_tokens.json context_block_tokens.blueprint =", p0["context_block_tokens"]["blueprint"],
      "(synthetic fixture; phase0 receipt has NO per-role compact blueprint figures)")

# Compare against developer-recorded figures.
dev = json.loads((snap_dir / "phase1a_current_tokens.json").read_text())["blueprint_fallback_rate"]["aggregate"]
cal = json.loads((WT / "tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json").read_text())
print("\n=== COMPARE vs developer records ===")
for key in ("mean", "median", "worst"):
    print(f"  o200k {key:7s}: measured={ref['o'][key]} snapshot={dev['scoped_tokens_o200k_base'][key]} calib={cal['band'].get(key+'_o200k_base')}")
for key in ("mean", "median", "worst"):
    print(f"  cl100k {key:7s}: measured={ref['c'][key]} snapshot={dev['scoped_tokens_cl100k_base'][key]} calib={cal['band'].get(key+'_cl100k_base')}")
print(f"  fallback: measured={ref['fallback']}/{len(entries)} snapshot={dev['fallback_count']}/{dev['corpus_size']} calib_pct={cal['band']['fallback_rate_pct']}")
print("  frozen_tau =", cal["frozen_tau"], "(plan reference tau =", cal["deviation_from_plan_reference_tau"]["plan_reference_tau"], ")")
