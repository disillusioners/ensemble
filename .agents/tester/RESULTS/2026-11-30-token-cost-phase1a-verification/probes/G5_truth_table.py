#!/usr/bin/env python3
"""G5 per-cell worker: one isolated subprocess per (switch, value) cell.

Prints exactly one RESULT line: RESULT|<switch>|<value_label>|<bool>.
Asserts that the imported daemon modules resolve under --tree (the venv's
editable install points at the stale main checkout, so PYTHONPATH must win).
"""
from __future__ import annotations

import argparse
import importlib
import os

# switch env var -> (module, PUBLIC wrapper name)
SWITCHES = {
    "ENSEMBLE_SLIM_TOOL_DOCSTRINGS": ("daemon.tools._schema_registry", "slim_docstrings_enabled"),
    "ENSEMBLE_BASH_COMPACT": ("daemon.tools._tail_truncate", "bash_compact_enabled"),
    "ENSEMBLE_PROC_LOGS_BOUND": ("daemon.tools.proc_tools", "proc_logs_bound_enabled"),
    "ENSEMBLE_BLUEPRINT_PROGRESSIVE": ("daemon.services.context_messages", "blueprint_progressive_enabled"),
    "ENSEMBLE_METADATA_ABSOLUTE_CAP": ("daemon.services.context_messages", "metadata_absolute_cap_enabled"),
    "ENSEMBLE_SKILL_DEDUP_TURN1": ("daemon.services.skill_identity_dedupe", "turn1_skill_dedup_enabled"),
    "ENSEMBLE_BLUEPRINT_SCOPE_TRIM": ("daemon.services.context_messages", "blueprint_scope_trim_enabled"),
}


def _assert_tree(module_name: str, tree: str) -> str:
    mod = importlib.import_module(module_name)
    path = os.path.realpath(mod.__file__ or "")
    root = os.path.realpath(tree)
    if not path.startswith(root + os.sep):
        raise AssertionError(
            f"TREE_TRAP: {module_name}.__file__={path} not under {root}"
        )
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", required=True)
    ap.add_argument("--switch", required=True)
    ap.add_argument("--value", required=True, help="__UNSET__ means absent")
    args = ap.parse_args()

    if args.switch not in SWITCHES:
        raise SystemExit(f"unknown switch {args.switch}")
    modname, funcname = SWITCHES[args.switch]

    # Guarantee absence for the UNSET cell (defence against ambient value).
    if args.value == "__UNSET__":
        os.environ.pop(args.switch, None)
    else:
        os.environ[args.switch] = args.value

    # Binding assertion: the tree under test must own the module, not the
    # stale editable install in the canonical checkout.
    cm_path = _assert_tree("daemon.services.context_messages", args.tree)
    target_path = _assert_tree(modname, args.tree)
    wrapper = getattr(importlib.import_module(modname), funcname)
    result = bool(wrapper())

    print(f"FILE|context_messages|{cm_path}")
    print(f"FILE|{modname}|{target_path}")
    print(f"RESULT|{args.switch}|{args.value}|{result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
