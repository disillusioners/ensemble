#!/usr/bin/env python3
"""G4_report.py — render the human-readable G4 gate report from G4_matrix.json."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

C1 = "C1_prog_unset_scope_unset"
C2 = "C2_prog_unset_scope_0"
C3 = "C3_prog_0_scope_unset"
C4 = "C4_prog_0_scope_0"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--matrix", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--extra", action="append", default=[])
    args = ap.parse_args(argv)

    d = json.loads(Path(args.matrix).read_text(encoding="utf-8"))
    p = d["provenance"]
    pop = d["population"]
    chk = d["checks"]
    ac15 = d["ac15_artefact_verification"]
    L: list[str] = []
    A = L.append

    A("GATE G4 — 2x2 lever matrix: per-role blueprint render byte-identity")
    A("Phase 1a verification — agents-ensemble / Token Cost Optimization")
    A("='scoped blueprint render for roles WITHOUT blueprint_get'")
    A("=" * 100)
    A("")
    A("## 1. PROVENANCE")
    A(f"  HEAD tree        : {p['head_tree']}")
    A(f"  HEAD sha         : {p['head_sha']}")
    A(f"  HEAD cm module   : {p['head_context_messages_file']}")
    A(f"  HEAD import guard: {p['head_import_guard']}  (resolved module is under the tree under test)")
    A(f"  HEAD scoper      : present={p['head_scoper_available']}  encoder={p['head_encoder_status']}")
    A(f"  BASE tree        : {p['base_tree']}")
    A(f"  BASE sha         : {p['base_sha']}")
    A(f"  BASE cm module   : {p['base_context_messages_file']}")
    A(f"  BASE import guard: {p['base_import_guard']}")
    A(f"  BASE scoper      : present={p['base_scoper_available']} (pre-1a: the scope lever does not exist)")
    A(f"  FIXTURE          : {p['fixture']['path']}")
    A(f"                     sha256={p['fixture']['sha256']} (pinned+verified={p['fixture']['sha256_verified']})")
    A(f"                     rows={p['fixture']['row_count']} bytes={p['fixture']['bytes']} content_chars={p['fixture']['content_chars_total']}")
    A(f"                     names={p['fixture']['names']}")
    A(f"  TASK TEXT        : {p['task_text']['source']}  file={p['task_text']['file']}")
    A(f"                     sha256={p['task_text']['sha256']} chars={p['task_text']['chars']} "
      f"whitespace_tokens={p['task_text']['whitespace_tokens']}")
    A(f"                     manifest_sha256={p['task_text']['manifest_sha256']} "
      f"sha_matches_manifest={p['task_text']['sha256_matches_manifest']} "
      f"chars_match_manifest={p['task_text']['chars_match_manifest']}")
    A("                     (this is the harness' own default scope-seam text: _default_scope_query() -> corpus[0])")
    A("")
    A("## 2. POPULATION — 51 receivers")
    A(f"  rule: agents/*/meta.json (bracket-named dirs read literally) minus '_'-prefixed dirs minus opt-outs")
    A(f"  meta.json files on disk : {pop['meta_files_on_disk']}")
    A(f"  '_'-prefixed dirs skipped: {pop['underscore_skipped']}  (count={len(pop['underscore_skipped'])})")
    A(f"  opt-outs removed        : {pop['opted_out']}  (count={len(pop['opted_out'])})")
    A(f"  roles without meta.json : {pop['roles_without_meta']}")
    A(f"  RECEIVERS               : {pop['count']}")
    A(f"    tool-bearing (gate says blueprint_get) : {len(pop['tool_bearing'])} -> {pop['tool_bearing']}")
    A(f"    tool-less (scannable)                   : {pop['tool_less_count']} -> {pop['tool_less']}")
    A(f"    capability AMBIGUOUS (rule 7)           : {len(pop['capability_ambiguous'])} -> {pop['capability_ambiguous']}")
    A(f"    'gate tool-less + ambiguous'            : {pop['gate_tool_less_plus_ambiguous']} "
      f"(= 47 scannable + watcher; plan §4.5 rule 7 removes watcher from the scannable set)")
    A("")
    A("## 3. THE 2x2 MATRIX (column digest = sha256 over the SORTED list of the 51 per-role sha256)")
    A("")
    hdr = f"  {'cell':<30} {'column digest (sha256 of sorted sha list)':<68} {'distinct':<9} classes"
    A(hdr)
    A("  " + "-" * (len(hdr) + 40))
    for cell, t in d["matrix_table"]["head"].items():
        cl = t["classes"]
        A(f"  {cell:<30} {t['sha256_of_sorted_sha256_list']:<68} {t['distinct_sha256_count']:<9} "
          f"compact={len(cl['compact_index'])} scoped={len(cl['scoped'])} full={len(cl['full_verbatim'])}")
    for cell, t in d["matrix_table"]["base"].items():
        A(f"  {cell:<30} {t['sha256_of_sorted_sha256_list']:<68} {t['distinct_sha256_count']:<9} BASE")
    A("")
    A("  rendered sizes (chars):")
    for cell, t in d["matrix_table"]["head"].items():
        A(f"    {cell:<30} {t['chars_by_class']}")
    A("")
    A("  COLUMN-DIGEST EQUALITIES:")
    hd = d["matrix_table"]["head"]
    bd = d["matrix_table"]["base"]
    A(f"    HEAD C2 (scope OFF) == BASE progressive-UNSET : "
      f"{hd[C2]['sha256_of_sorted_sha256_list'] == bd[C1]['sha256_of_sorted_sha256_list']}")
    A(f"    HEAD C3 (prog 0)    == BASE progressive-0    : "
      f"{hd[C3]['sha256_of_sorted_sha256_list'] == bd[C3]['sha256_of_sorted_sha256_list']}")
    A(f"    HEAD C4 (prog 0)    == BASE progressive-0    : "
      f"{hd[C4]['sha256_of_sorted_sha256_list'] == bd[C3]['sha256_of_sorted_sha256_list']}")
    A(f"    HEAD C3 == HEAD C4 (scope lever is a no-op at prog 0): "
      f"{hd[C3]['sha256_of_sorted_sha256_list'] == hd[C4]['sha256_of_sorted_sha256_list']}")
    A(f"    HEAD C1 != BASE prog-UNSET (the ONLY behavioural delta): "
      f"{hd[C1]['sha256_of_sorted_sha256_list'] != bd[C1]['sha256_of_sorted_sha256_list']}")
    A("")
    A("## 4. CHECK (a) — tool-bearing roles (explorer / tester / wanderer)")
    a = chk["a_tool_bearing"]
    A(f"  reading B (HEAD vs BASE at the SAME progressive state — the AC2 wording): "
      f"{a['reading_B_head_vs_base_per_progressive_state']['verdict']}")
    for role, v in a["reading_B_head_vs_base_per_progressive_state"]["per_role"].items():
        A(f"    {role:<10} HEAD C1={v['head_C1'][:16]} C2={v['head_C2'][:16]} C3={v['head_C3'][:16]} C4={v['head_C4'][:16]}")
        A(f"    {'':<10} BASE prog-unset={v['base_progressive_unset'][:16]} prog-0={v['base_progressive_0'][:16]}")
        A(f"    {'':<10} C1==BASE_unset:{v['head_C1_eq_base_prog_unset']}  C2==BASE_unset:{v['head_C2_eq_base_prog_unset']}"
          f"  C3==BASE_0:{v['head_C3_eq_base_prog_0']}  C4==BASE_0:{v['head_C4_eq_base_prog_0']}")
    A(f"  reading A (all 4 HEAD cells mutually identical — literal task wording): "
      f"{a['reading_A_all_4_head_cells_mutually_identical']['verdict']}")
    A(f"    distinct HEAD cells per tool-bearing role: {a['reading_A_all_4_head_cells_mutually_identical']['distinct_head_cells_per_tool_bearing_role']}")
    A(f"    {a['reading_A_all_4_head_cells_mutually_identical']['note']}")
    A(f"  scope lever is a no-op for tool-bearing roles: "
      f"{a['scope_lever_is_a_noop_for_tool_bearing_roles']['verdict']}")
    A(f"    {a['scope_lever_is_a_noop_for_tool_bearing_roles']['note']}")
    A("")
    A("## 5. CHECK (b) — SCOPE_TRIM=0 ⇒ today's block, byte-identical (AC3 / GR4)")
    b = chk["b_scope_off_equals_today"]
    A(f"  VERDICT: {b['verdict']}")
    A(f"    roles differing HEAD C2 vs BASE progressive-UNSET : {len(b['roles_differing_C2_vs_BASE_prog_unset'])}"
      f" {b['roles_differing_C2_vs_BASE_prog_unset']}")
    A(f"    roles differing HEAD C4 vs BASE progressive-0     : {len(b['roles_differing_C4_vs_BASE_prog_0'])}"
      f" {b['roles_differing_C4_vs_BASE_prog_0']}")
    A("")
    A("## 6. CHECK (c) — PROGRESSIVE=0 x SCOPE_TRIM=UNSET ⇒ today's block (AC15)")
    c = chk["c_prog0_scope_unset_equals_today"]
    A(f"  VERDICT: {c['verdict']}")
    A(f"    roles differing HEAD C3 vs BASE progressive-0: {len(c['roles_differing_C3_vs_BASE_prog_0'])}"
      f" {c['roles_differing_C3_vs_BASE_prog_0']}")
    A("")
    A("## 7. CHECK (d) — the ONLY behavioural delta (PROGRESSIVE=UNSET x SCOPE_TRIM=UNSET)")
    dd = chk["d_only_behavioural_delta"]
    A(f"  VERDICT: {dd['verdict']}")
    A(f"    DIFFER from BASE (scoped render): {dd['differing_roles_count']}")
    for r in dd["differing_roles"]:
        v = dd["scoped_roles_detail"][r]
        A(f"      {r:<18} cap={v['capability']:<22} chars {v['head_C1_chars']} (base {v['base_C1_chars']}, "
          f"{v['chars_pct_of_base']}% of base)  sha {v['head_C1_sha256'][:16]}")
    A(f"    BYTE-IDENTICAL to BASE: {dd['identical_roles_count']}")
    for r, v in dd["identical_roles_detail"].items():
        A(f"      {r:<18} cap={v['capability']:<22} sha {v['head_C1_sha256'][:16]} == base {v['base_C1_sha256'][:16]}"
          f"  chars {v['head_C1_chars']}")
        A(f"      {'':<18} rule fired: {v['fail_open_rule']}  reason: {v['fail_open_reason']}")
        A(f"      {'':<18} {v['explanation']}")
    A("")
    A("## 8. INDEPENDENT AC15 ARTEFACT VERIFICATION")
    A(f"  committed artefact : {ac15['committed_artefact']}")
    A(f"    sha256            : {ac15['committed_artefact_sha256']}")
    A(f"  my re-run snapshot : {ac15['rerun_snapshot']}")
    A(f"    sha256            : {ac15['rerun_snapshot_sha256']}")
    A(f"  re-run BYTE-IDENTICAL to the committed artefact: {ac15['rerun_is_byte_identical_to_committed']}")
    A(f"  VERDICT: {ac15['verdict']}  (roles compared={ac15['roles_compared']}, mismatches={len(ac15['mismatches'])})")
    A(f"  comparison basis: {ac15['comparison_basis']}")
    A("")
    A("## 9. EVIDENCE PATHS")
    for line in args.extra:
        A(f"  {line}")
    A("")
    out = Path(args.out)
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(L)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
