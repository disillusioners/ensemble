#!/usr/bin/env python3
"""G5-P1b tree-root assertion probe."""
from __future__ import annotations
import os
import sys

tree = os.path.realpath(sys.argv[1])
mods = [
    "daemon.services.context_messages",
    "daemon.services._blueprint_scope",
    "daemon.tools.bash",
    "daemon.tools.proc_tools",
]
bad = 0
for m in mods:
    mod = __import__(m, fromlist=["x"])
    p = os.path.realpath(mod.__file__ or "")
    ok = p.startswith(tree + os.sep)
    print(f"{m} -> {p} tree_ok={ok}")
    if not ok:
        bad += 1
print("TREE_ASSERT_OK" if bad == 0 else f"TREE_ASSERT_FAIL bad={bad}")
raise SystemExit(0 if bad == 0 else 1)
