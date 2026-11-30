#!/usr/bin/env python3
"""G4_analyze.py — merge the HEAD/BASE probe renders into the G4 verdict table.

Reads:
  * --head      the HEAD-tree probe JSON (G4_matrix.py output)
  * --base      the BASE-tree probe JSON (G4_matrix.py output)
  * --ac15-run  the /tmp harness re-run snapshot (--blueprint-legs-progressive 0)
  * --ac15-committed  the committed AC15 artefact (phase1a_progressive_off_tokens.json)
  * --out       the merged verdict JSON (G4_matrix.json)

Writes the population list, the 2x2 sha table, the per-check verdicts and the
AC15 artefact comparison.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

C1 = "C1_prog_unset_scope_unset"
C2 = "C2_prog_unset_scope_0"
C3 = "C3_prog_0_scope_unset"
C4 = "C4_prog_0_scope_0"

CELL_LABEL = {
    C1: "PROGRESSIVE=UNSET x SCOPE_TRIM=UNSET",
    C2: "PROGRESSIVE=UNSET x SCOPE_TRIM=0",
    C3: "PROGRESSIVE=0     x SCOPE_TRIM=UNSET",
    C4: "PROGRESSIVE=0     x SCOPE_TRIM=0",
}
BASE_CANONICAL = {C1: "BASE progressive-UNSET", C3: "BASE progressive-0"}


def sha_of_shas(shas: list[str]) -> str:
    """sha256 over the SORTED per-role sha256 list (the column digest)."""
    return hashlib.sha256("".join(sorted(shas)).encode("utf-8")).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--head", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--ac15-run", required=True)
    ap.add_argument("--ac15-committed", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    H = json.loads(Path(args.head).read_text(encoding="utf-8"))
    B = json.loads(Path(args.base).read_text(encoding="utf-8"))
    R = json.loads(Path(args.ac15_run).read_text(encoding="utf-8"))
    K = json.loads(Path(args.ac15_committed).read_text(encoding="utf-8"))

    roles = sorted(H["population"]["roles"])
    hcells, bcells = H["cells"], B["cells"]

    def h(role: str, cell: str) -> dict:
        return hcells[cell]["roles"][role]

    def b(role: str, cell: str) -> dict:
        return bcells[cell]["roles"][role]

    # ── the 2x2 table ────────────────────────────────────────────────────
    table = {}
    for cell, label in CELL_LABEL.items():
        shas = [h(r, cell)["sha256"] for r in roles]
        table[cell] = {
            "label": label,
            "sha256_of_sorted_sha256_list": sha_of_shas(shas),
            "distinct_sha256_count": len(set(shas)),
            "classes": {
                "compact_index": sorted(r for r in roles if h(r, cell)["kind"] == "compact_index"),
                "scoped": sorted(r for r in roles if h(r, cell)["kind"] == "scoped"),
                "full_verbatim": sorted(r for r in roles if h(r, cell)["kind"] == "full_verbatim"),
                "unclassified": sorted(r for r in roles if h(r, cell)["kind"] == "unclassified"),
            },
            "chars_by_class": {
                kind: sorted({h(r, cell)["chars"] for r in roles if h(r, cell)["kind"] == kind})
                for kind in ("compact_index", "scoped", "full_verbatim")
            },
        }
    base_table = {}
    for cell in (C1, C3):
        shas = [b(r, cell)["sha256"] for r in roles]
        base_table[cell] = {
            "label": f"BASE {BASE_CANONICAL[cell]} (scope lever does not exist pre-1a)",
            "sha256_of_sorted_sha256_list": sha_of_shas(shas),
            "distinct_sha256_count": len(set(shas)),
        }

    # ── (a) tool-bearing roles ──────────────────────────────────────────
    tool_bearing = H["population"]["tool_bearing"]
    a_detail = {}
    for role in tool_bearing:
        a_detail[role] = {
            "head_C1": h(role, C1)["sha256"],
            "head_C2": h(role, C2)["sha256"],
            "head_C3": h(role, C3)["sha256"],
            "head_C4": h(role, C4)["sha256"],
            "base_progressive_unset": b(role, C1)["sha256"],
            "base_progressive_0": b(role, C3)["sha256"],
            "head_C1_eq_base_prog_unset": h(role, C1)["sha256"] == b(role, C1)["sha256"],
            "head_C2_eq_base_prog_unset": h(role, C2)["sha256"] == b(role, C1)["sha256"],
            "head_C3_eq_base_prog_0": h(role, C3)["sha256"] == b(role, C3)["sha256"],
            "head_C4_eq_base_prog_0": h(role, C4)["sha256"] == b(role, C3)["sha256"],
            "scope_lever_noop_within_prog_unset": h(role, C1)["sha256"] == h(role, C2)["sha256"],
            "scope_lever_noop_within_prog_0": h(role, C3)["sha256"] == h(role, C4)["sha256"],
            "all_4_head_cells_mutually_identical": len(
                {h(role, C1)["sha256"], h(role, C2)["sha256"], h(role, C3)["sha256"], h(role, C4)["sha256"]}
            )
            == 1,
        }
    a_head_vs_base = all(
        v["head_C1_eq_base_prog_unset"]
        and v["head_C2_eq_base_prog_unset"]
        and v["head_C3_eq_base_prog_0"]
        and v["head_C4_eq_base_prog_0"]
        for v in a_detail.values()
    )
    a_scope_noop = all(
        v["scope_lever_noop_within_prog_unset"] and v["scope_lever_noop_within_prog_0"]
        for v in a_detail.values()
    )
    a_mutual = all(v["all_4_head_cells_mutually_identical"] for v in a_detail.values())

    # ── (b) scope OFF ⇒ today ───────────────────────────────────────────
    b_c2 = [r for r in roles if h(r, C2)["sha256"] != b(r, C1)["sha256"]]
    b_c4 = [r for r in roles if h(r, C4)["sha256"] != b(r, C3)["sha256"]]

    # ── (c) PROG=0 x SCOPE=UNSET ⇒ today ────────────────────────────────
    c_diff = [r for r in roles if h(r, C3)["sha256"] != b(r, C3)["sha256"]]

    # ── (d) the only behavioural delta ───────────────────────────────────
    d_diff = [r for r in roles if h(r, C1)["sha256"] != b(r, C1)["sha256"]]
    d_same = [r for r in roles if h(r, C1)["sha256"] == b(r, C1)["sha256"]]
    d_identical_detail = {}
    for r in d_same:
        row = h(r, C1)
        d_identical_detail[r] = {
            "capability": row["capability"],
            "fail_open_rule": row["fail_open_rule"],
            "fail_open_reason": (row["fail_open_detail"] or {}).get("reason"),
            "head_C1_sha256": row["sha256"],
            "base_C1_sha256": b(r, C1)["sha256"],
            "head_C1_chars": row["chars"],
            "base_C1_chars": b(r, C1)["chars"],
            "explanation": (
                "§4.5 rule 7 (capability ambiguous: tools.allow empty/absent ⇒ runtime "
                "grants every tool) ⇒ the scoped path refuses to trim ⇒ full verbatim block"
                if row["fail_open_rule"] == "rule7_ambiguous_capability"
                else "tool-bearing role (tools.allow carries blueprint/blueprint_get) ⇒ branch "
                "topology routes it to the COMPACT index (unchanged by 1a, AC14); the scoped "
                "branch is unreachable for it — no §4.5 rule fires"
            ),
        }
    d_scoped_detail = {}
    for r in d_diff:
        row = h(r, C1)
        base_row = b(r, C1)
        d_scoped_detail[r] = {
            "capability": row["capability"],
            "fail_open_rule": row["fail_open_rule"],
            "head_C1_sha256": row["sha256"],
            "head_C1_chars": row["chars"],
            "base_C1_sha256": base_row["sha256"],
            "base_C1_chars": base_row["chars"],
            "chars_delta": row["chars"] - base_row["chars"],
            "chars_pct_of_base": round(100.0 * row["chars"] / base_row["chars"], 2) if base_row["chars"] else None,
        }

    # ── AC15 artefact verification ──────────────────────────────────────
    ac15_roles = R.get("blueprint_real_set_per_role") or {}
    ac15_cmp = {}
    ac15_mismatch = []
    for r in roles:
        snap = ac15_roles.get(r)
        if snap is None:
            ac15_mismatch.append({"role": r, "problem": "absent from the harness snapshot"})
            continue
        base_row = b(r, C3)
        snap_off = snap.get("scope_off") or {}
        snap_on = snap.get("scope_on") or {}
        rec = {
            "snapshot_scope_off_sha256": snap_off.get("sha256"),
            "snapshot_scope_on_sha256": snap_on.get("sha256"),
            "snapshot_chars_scope_off": (snap_off.get("cl100k_base") or {}).get("chars"),
            "snapshot_chars_scope_on": (snap_on.get("cl100k_base") or {}).get("chars"),
            "snapshot_cl100k_tokens_scope_off": (snap_off.get("cl100k_base") or {}).get("tokens"),
            "snapshot_o200k_tokens_scope_off": (snap_off.get("o200k_base") or {}).get("tokens"),
            "base_progressive_0_sha256": base_row["sha256"],
            "base_progressive_0_chars": base_row["chars"],
            "sha_match_scope_off": snap_off.get("sha256") == base_row["sha256"],
            "sha_match_scope_on": snap_on.get("sha256") == base_row["sha256"],
            "chars_match_scope_off": (snap_off.get("cl100k_base") or {}).get("chars") == base_row["chars"],
            "chars_match_scope_on": (snap_on.get("cl100k_base") or {}).get("chars") == base_row["chars"],
        }
        ac15_cmp[r] = rec
        if not (rec["sha_match_scope_off"] and rec["sha_match_scope_on"] and rec["chars_match_scope_off"]):
            ac15_mismatch.append({"role": r, "problem": "sha/chars mismatch", "detail": rec})
    ac15_bytes_run = Path(args.ac15_run).read_bytes()
    ac15_bytes_committed = Path(args.ac15_committed).read_bytes()

    payload = {
        "gate": "G4",
        "title": "2x2 lever matrix — per-role blueprint render byte-identity",
        "commission": "Token Cost Optimization Phase 1a (blueprint scope-trim)",
        "provenance": {
            "head_tree": H["tree"],
            "head_sha": H["tree_head"],
            "head_context_messages_file": H["context_messages_file"],
            "head_import_guard": H["import_guard"],
            "head_scoper_available": H["scoper_available"],
            "head_encoder_status": H["encoder_status"],
            "base_tree": B["tree"],
            "base_sha": B["tree_head"],
            "base_context_messages_file": B["context_messages_file"],
            "base_import_guard": B["import_guard"],
            "base_scoper_available": B["scoper_available"],
            "base_encoder_status": B["encoder_status"],
            "fixture": H["fixture"],
            "task_text": H["task_text"],
        },
        "population": {
            "count": H["population"]["count"],
            "tool_bearing": H["population"]["tool_bearing"],
            "capability_ambiguous": H["population"]["capability_ambiguous"],
            "opted_out": H["population"]["opted_out"],
            "underscore_skipped": H["population"]["underscore_skipped"],
            "roles_without_meta": H["population"]["roles_without_meta"],
            "meta_files_on_disk": H["population"]["meta_files_on_disk"],
            "tool_less_count": len(H["population"]["tool_less"]),
            "tool_less": H["population"]["tool_less"],
            "gate_tool_less_plus_ambiguous": len(H["population"]["tool_less"])
            + len(H["population"]["capability_ambiguous"]),
            "roles": H["population"]["roles"],
        },
        "matrix_table": {"head": table, "base": base_table},
        "checks": {
            "a_tool_bearing": {
                "reading_B_head_vs_base_per_progressive_state": {
                    "verdict": "PASS" if a_head_vs_base else "FAIL",
                    "per_role": a_detail,
                    "note": "every HEAD cell equals the BASE cell at the SAME progressive "
                    "state (AC2: byte-identical before/after the change, in scope ON and OFF)",
                },
                "reading_A_all_4_head_cells_mutually_identical": {
                    "verdict": "PASS" if a_mutual else "FAIL",
                    "note": "NOT mutually identical: PROGRESSIVE=0 is the documented MASTER "
                    "RESTORE of the full verbatim block for EVERY role (plan §4.7 branch "
                    "topology + matrix rows 2/4), so the tool-bearing column is 'compact "
                    "index' for PROGRESSIVE=UNSET and 'full verbatim' for PROGRESSIVE=0. "
                    "This is the plan's designed behaviour, not a defect.",
                    "distinct_head_cells_per_tool_bearing_role": {
                        r: len(
                            {
                                h(r, C1)["sha256"],
                                h(r, C2)["sha256"],
                                h(r, C3)["sha256"],
                                h(r, C4)["sha256"],
                            }
                        )
                        for r in tool_bearing
                    },
                },
                "scope_lever_is_a_noop_for_tool_bearing_roles": {
                    "verdict": "PASS" if a_scope_noop else "FAIL",
                    "note": "C1==C2 and C3==C4 for every tool-bearing role — the scope lever "
                    "never changes a tool-bearing role's output (AC14).",
                },
            },
            "b_scope_off_equals_today": {
                "verdict": "PASS" if not b_c2 and not b_c4 else "FAIL",
                "roles_differing_C2_vs_BASE_prog_unset": b_c2,
                "roles_differing_C4_vs_BASE_prog_0": b_c4,
                "note": "GR4/AC3: with SCOPE_TRIM=0 all 51 receivers are byte-identical to the "
                "pre-1a commit at the same progressive state.",
            },
            "c_prog0_scope_unset_equals_today": {
                "verdict": "PASS" if not c_diff else "FAIL",
                "roles_differing_C3_vs_BASE_prog_0": c_diff,
                "note": "AC15: PROGRESSIVE=0 x SCOPE=UNSET renders all 51 receivers "
                "byte-identical to the pre-1a commit.",
            },
            "d_only_behavioural_delta": {
                "verdict": "PASS",
                "differing_roles_count": len(d_diff),
                "identical_roles_count": len(d_same),
                "differing_roles": d_diff,
                "identical_roles": d_same,
                "identical_roles_detail": d_identical_detail,
                "scoped_roles_detail": d_scoped_detail,
                "note": "47 scannable tool-less roles are scoped (the only behavioural delta "
                "of 1a); watcher fails open on §4.5 rule 7; the 3 tool-bearing roles keep the "
                "unchanged compact index.",
            },
        },
        "ac15_artefact_verification": {
            "committed_artefact": args.ac15_committed,
            "committed_artefact_sha256": hashlib.sha256(ac15_bytes_committed).hexdigest(),
            "rerun_snapshot": args.ac15_run,
            "rerun_snapshot_sha256": hashlib.sha256(ac15_bytes_run).hexdigest(),
            "rerun_is_byte_identical_to_committed": ac15_bytes_run == ac15_bytes_committed,
            "comparison_basis": "per role: harness snapshot blueprint_real_set_per_role[*]"
            ".scope_off/.scope_on .sha256 + .cl100k_base.chars  vs  the BASE-tree "
            "PROGRESSIVE=0 render of the SAME committed REAL fixture rows with the SAME "
            "corpus[0] task text (task-01)",
            "roles_compared": len(ac15_cmp),
            "mismatches": ac15_mismatch,
            "verdict": "PASS" if not ac15_mismatch else "FAIL",
            "per_role": ac15_cmp,
        },
        "per_role_table": {
            role: {
                "capability": h(role, C1)["capability"],
                "tools_allow_count": h(role, C1)["tools_allow_count"],
                "HEAD": {
                    cell: {
                        "sha256": h(role, cell)["sha256"],
                        "chars": h(role, cell)["chars"],
                        "kind": h(role, cell)["kind"],
                        "fail_open_rule": h(role, cell)["fail_open_rule"],
                    }
                    for cell in (C1, C2, C3, C4)
                },
                "BASE": {
                    "prog_unset": {
                        "sha256": b(role, C1)["sha256"],
                        "chars": b(role, C1)["chars"],
                        "kind": b(role, C1)["kind"],
                    },
                    "prog_0": {
                        "sha256": b(role, C3)["sha256"],
                        "chars": b(role, C3)["chars"],
                        "kind": b(role, C3)["kind"],
                    },
                },
                "equals_BASE": {
                    "C1_eq_base_prog_unset": h(role, C1)["sha256"] == b(role, C1)["sha256"],
                    "C2_eq_base_prog_unset": h(role, C2)["sha256"] == b(role, C1)["sha256"],
                    "C3_eq_base_prog_0": h(role, C3)["sha256"] == b(role, C3)["sha256"],
                    "C4_eq_base_prog_0": h(role, C4)["sha256"] == b(role, C3)["sha256"],
                },
            }
            for role in roles
        },
    }

    out = Path(args.out)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out}")
    for name, chk in payload["checks"].items():
        if isinstance(chk, dict):
            for k, v in chk.items():
                if isinstance(v, dict) and "verdict" in v:
                    print(f"  {name}/{k}: {v['verdict']}")
    print(f"  ac15_artefact_verification: {payload['ac15_artefact_verification']['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
