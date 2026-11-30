#!/usr/bin/env python3
"""G4_env_crosscheck.py — prove the 2x2 matrix cells are driven by the env at
CALL time (not at import time) and that every cell is reproducible in a FRESH
process.

For each cell the probe is re-run in a subprocess whose AMBIENT env is set to
the OPPOSITE of the cell (progressive/scope flipped), and the resulting per-role
sha256 map is compared with the in-process render of the same cell.

A renderer that baked the switch at import time would follow the AMBIENT env
and produce the opposite cell's shas — the comparison would then FAIL.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import subprocess
import sys
from pathlib import Path

CELLS = {
    "C1_prog_unset_scope_unset": (None, None, "0", "0"),
    "C2_prog_unset_scope_0": (None, "0", "0", None),
    "C3_prog_0_scope_unset": ("0", None, None, "0"),
    "C4_prog_0_scope_0": ("0", "0", None, None),
}
PROG = "ENSEMBLE_BLUEPRINT_PROGRESSIVE"
SCOPE = "ENSEMBLE_BLUEPRINT_SCOPE_TRIM"


def run_cell(tree: str, probe: str, fixture: str, corpus: str, cell: str, ambient: dict) -> dict:
    env = dict(os.environ)
    for key in (PROG, SCOPE):
        env.pop(key, None)
    env.update(ambient)
    env["PYTHONPATH"] = tree
    out = str(Path(tempfile.gettempdir()) / f"g4_crosscheck_{cell}.json")
    cmd = [
        sys.executable,
        probe,
        "--tree",
        tree,
        "--out",
        out,
        "--fixture",
        fixture,
        "--corpus-dir",
        corpus,
        "--cell",
        cell,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300, env=env, check=False)
    if res.returncode != 0:
        raise SystemExit(f"probe failed for {cell}: rc={res.returncode}\n{res.stdout}\n{res.stderr}")
    return json.loads(Path(out).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tree", required=True)
    ap.add_argument("--probe", required=True)
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--corpus-dir", required=True)
    ap.add_argument("--reference", required=True, help="the in-process probe JSON")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    ref = json.loads(Path(args.reference).read_text(encoding="utf-8"))
    results = {}
    all_ok = True
    for cell, (prog, scope, amb_prog, amb_scope) in CELLS.items():
        ambient = {}
        if amb_prog is not None:
            ambient[PROG] = amb_prog
        if amb_scope is not None:
            ambient[SCOPE] = amb_scope
        fresh = run_cell(args.tree, args.probe, args.fixture, args.corpus_dir, cell, ambient)
        fresh_roles = fresh["cells"][cell]["roles"]
        ref_roles = ref["cells"][cell]["roles"]
        mismatched = sorted(
            r
            for r in ref_roles
            if fresh_roles[r]["sha256"] != ref_roles[r]["sha256"]
            or fresh_roles[r]["chars"] != ref_roles[r]["chars"]
        )
        ok = not mismatched
        all_ok = all_ok and ok
        results[cell] = {
            "ambient_env": ambient,
            "ambient_is_opposite_of_cell": True,
            "fresh_process_roles": len(fresh_roles),
            "mismatched_roles": mismatched,
            "reproducible": ok,
            "fresh_switch_state": {
                "progressive_enabled": fresh["cells"][cell]["progressive_enabled"],
                "scope_trim_enabled": fresh["cells"][cell]["scope_trim_enabled"],
            },
        }
        print(f"{cell}: ambient={ambient} reproducible={ok} mismatched={mismatched}")
    payload = {
        "probe": "G4_env_crosscheck",
        "tree": args.tree,
        "verdict": "PASS" if all_ok else "FAIL",
        "note": "each cell re-rendered in a FRESH process whose ambient env was the "
        "OPPOSITE of the cell; the per-role sha256+chars match the in-process render "
        "⇒ the renderer reads the switches at CALL time, not at import time, and every "
        "cell is reproducible.",
        "cells": results,
    }
    Path(args.out).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"wrote {args.out} verdict={payload['verdict']}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
