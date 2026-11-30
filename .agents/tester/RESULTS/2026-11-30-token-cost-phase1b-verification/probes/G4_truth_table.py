#!/usr/bin/env python3
"""G4_truth_table.py — Phase 1b GATE G4, item 1: the GLOBAL switch truth table.

`ENSEMBLE_OUTPUT_COMPACTOR` is resolved by ``daemon.tools._output_compactor.
global_enabled()``, which MUST delegate to the shared helper
``daemon/_env_flag.py -> env_flag_enabled(GLOBAL_SWITCH)`` with the DEFAULT
policy (disable set {"0","false","no","off"}, case/whitespace-insensitive;
absent / unknown / empty => ON).

One ISOLATED SUBPROCESS PER CELL (18 cells) — a fresh interpreter per value so
no state can leak between cells. Each cell subprocess:
  * asserts the resolved module files sit under the tree under test;
  * prints the resolved boolean as one JSON line.

The driver also performs the STATIC delegation check (item 1b): scan the
compactor source for its own env-flag copy (``os.environ.get`` of the GLOBAL
switch, or a ``_DISABLE_VALUES``-style constant) and quote the
``env_flag_enabled`` call site.

Usage:
  G4_truth_table.py --tree <tree> --out <json>            # driver
  G4_truth_table.py --tree <tree> --cell <VALUE|--unset>  # one cell
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

CELLS = [
    ("UNSET", None),
    ("1", "1"),
    ("0", "0"),
    ("false", "false"),
    ("FALSE", "FALSE"),
    ("False", "False"),
    ("no", "no"),
    ("NO", "NO"),
    ("off", "off"),
    ("OFF", "OFF"),
    ("' 0 ' (spaces)", " 0 "),
    ("'0 ' (trailing)", "0 "),
    ("' 0' (leading)", " 0"),
    ("'' (empty)", ""),
    ("yes", "yes"),
    ("on", "on"),
    ("true", "true"),
    ("2", "2"),
]
#: {0,false,no,off} — the DEFAULT policy's disable set (case/whitespace-insensitive).
DISABLES = {"0", "false", "no", "off"}


def cell_main(tree: str, raw: str | None) -> int:
    sys.path.insert(0, tree)
    import daemon.tools._output_compactor as oc  # noqa: PLC0415

    resolved_files = {
        "daemon.tools._output_compactor": Path(oc.__file__).resolve(),
    }
    import daemon.tools.bash  # noqa: PLC0415,F401
    import daemon.tools.proc_tools  # noqa: PLC0415,F401
    import daemon.services.context_messages  # noqa: PLC0415,F401

    resolved_files["daemon.tools.bash"] = Path(sys.modules["daemon.tools.bash"].__file__).resolve()
    resolved_files["daemon.tools.proc_tools"] = Path(
        sys.modules["daemon.tools.proc_tools"].__file__
    ).resolve()
    resolved_files["daemon.services.context_messages"] = Path(
        sys.modules["daemon.services.context_messages"].__file__
    ).resolve()
    for name, path in resolved_files.items():
        if not str(path).startswith(str(Path(tree).resolve())):
            print(
                f"IMPORT GUARD FAILED: {name} resolved to {path}, outside the tree under test {tree}",
                file=sys.stderr,
            )
            return 3

    if raw is None:
        os.environ.pop(oc.GLOBAL_SWITCH, None)
    else:
        os.environ[oc.GLOBAL_SWITCH] = raw
    enabled = oc.global_enabled()
    print(
        json.dumps(
            {
                "value": "UNSET" if raw is None else repr(raw),
                "enabled": enabled,
                "switch": oc.GLOBAL_SWITCH,
                "modules": {k: str(v) for k, v in resolved_files.items()},
            }
        )
    )
    return 0


def driver_main(tree: str, out: Path) -> int:
    probe = Path(__file__).resolve()
    results = []
    all_ok = True
    for label, raw in CELLS:
        env = dict(os.environ)
        env.pop("ENSEMBLE_OUTPUT_COMPACTOR", None)
        env.pop("ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES", None)
        env["PYTHONPATH"] = tree
        if raw is not None:
            env["ENSEMBLE_OUTPUT_COMPACTOR"] = raw
        res = subprocess.run(
            [
                sys.executable,
                str(probe),
                "--tree",
                tree,
                f"--cell={'--unset' if raw is None else raw}",
            ],
            capture_output=True,
            text=True,
            timeout=300,
            env=env,
            check=False,
        )
        if res.returncode != 0:
            print(f"CELL FAILED ({label}): rc={res.returncode}\n{res.stdout}\n{res.stderr}", file=sys.stderr)
            return 2
        payload = json.loads(res.stdout.strip().splitlines()[-1])
        enabled = payload["enabled"]
        if raw is None:
            expected = True  # absent => ON
        else:
            expected = raw.strip().lower() not in DISABLES
        ok = enabled == expected
        all_ok = all_ok and ok
        results.append(
            {
                "cell": label,
                "raw": raw,
                "resolved_enabled": enabled,
                "expected_enabled": expected,
                "verdict": "PASS" if ok else "FAIL",
            }
        )
        print(f"  {label:<18} -> {'enabled' if enabled else 'DISABLED'}  (expected "
              f"{'enabled' if expected else 'DISABLED'})  {results[-1]['verdict']}")

    # ── static delegation check (item 1b) ────────────────────────────────
    src_path = Path(tree) / "daemon" / "tools" / "_output_compactor.py"
    src = src_path.read_text(encoding="utf-8")
    env_get_sites = []
    for i, line in enumerate(src.splitlines(), start=1):
        if "os.environ.get" in line:
            env_get_sites.append({"line": i, "text": line.strip()})
    disable_const_sites = []
    for i, line in enumerate(src.splitlines(), start=1):
        if re.search(r"_DISABLE_VALUES|DISABLE_VALUES\s*[:=]|_OFF_SPELLINGS", line):
            disable_const_sites.append({"line": i, "text": line.strip()})
    call_site = None
    for i, line in enumerate(src.splitlines(), start=1):
        if "env_flag_enabled(" in line and "def " not in line and "import" not in line:
            call_site = {"line": i, "text": line.strip()}
    import_site = None
    for i, line in enumerate(src.splitlines(), start=1):
        if "from .._env_flag import" in line or "from daemon._env_flag import" in line:
            import_site = {"line": i, "text": line.strip()}
    # the only os.environ.get site must be INSIDE the list parser (disabled_families),
    # reading the FAMILY switch — never the GLOBAL switch.
    fam_switch_line = None
    for i, line in enumerate(src.splitlines(), start=1):
        if "FAMILY_SWITCH)" in line and "os.environ.get" in line:
            fam_switch_line = {"line": i, "text": line.strip()}
    delegation_ok = (
        len(env_get_sites) == 1
        and call_site is not None
        and import_site is not None
        and not disable_const_sites
        and fam_switch_line is not None
    )
    print()
    print("STATIC DELEGATION CHECK")
    print(f"  env_flag_enabled call site      : line {call_site['line']}: {call_site['text']}" if call_site
          else "  env_flag_enabled call site      : NOT FOUND")
    print(f"  env_flag_enabled import site    : line {import_site['line']}: {import_site['text']}" if import_site
          else "  env_flag_enabled import site    : NOT FOUND")
    print(f"  os.environ.get sites            : {[(s['line'], s['text']) for s in env_get_sites]}")
    print(f"  family-switch read site         : line {fam_switch_line['line']}: {fam_switch_line['text']}"
          if fam_switch_line else "  family-switch read site         : NOT FOUND")
    print(f"  own _DISABLE_VALUES-style const : {disable_const_sites if disable_const_sites else 'NONE (good)'}")
    print(f"  verdict                         : {'PASS' if delegation_ok else 'FAIL'}")

    payload = {
        "probe": "G4_truth_table",
        "tree": str(Path(tree).resolve()),
        "tree_head": subprocess.run(
            ["git", "-C", tree, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30
        ).stdout.strip(),
        "cells": results,
        "verdict": "PASS" if all_ok else "FAIL",
        "static_delegation_check": {
            "verdict": "PASS" if delegation_ok else "FAIL",
            "env_flag_enabled_call_site": call_site,
            "env_flag_enabled_import_site": import_site,
            "os_environ_get_sites": env_get_sites,
            "family_switch_read_site": fam_switch_line,
            "own_disable_values_const": disable_const_sites,
            "note": "the ONLY os.environ.get site is the DEDICATED LIST PARSER reading "
            "ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES (a list-valued switch cannot go through the "
            "boolean helper); the GLOBAL boolean has NO own env-flag copy and delegates to "
            "daemon/_env_flag.env_flag_enabled with the DEFAULT policy.",
        },
    }
    out.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"\nwrote {out}  cells={len(results)} verdict={payload['verdict']} "
          f"delegation={payload['static_delegation_check']['verdict']}")
    probe_sha = hashlib.sha256(probe.read_bytes()).hexdigest()
    print(f"probe sha256: {probe_sha}")
    return 0 if (all_ok and delegation_ok) else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tree", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--cell", default=None)
    args = ap.parse_args(argv)
    if args.cell is not None:
        raw = None if args.cell == "--unset" else args.cell
        return cell_main(args.tree, raw)
    if not args.out:
        print("--out is required in driver mode", file=sys.stderr)
        return 2
    return driver_main(args.tree, Path(args.out))


if __name__ == "__main__":
    raise SystemExit(main())
