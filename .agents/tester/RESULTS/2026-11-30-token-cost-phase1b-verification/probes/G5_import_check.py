#!/usr/bin/env python3
"""G5 explicit PUBLIC-name importability check at HEAD (and 7th switch)."""
from __future__ import annotations

import os
import sys

checks = [
    ("daemon.tools._schema_registry", "slim_docstrings_enabled"),
    ("daemon.tools._tail_truncate", "bash_compact_enabled"),
    ("daemon.tools.proc_tools", "proc_logs_bound_enabled"),
    ("daemon.services.context_messages", "blueprint_progressive_enabled"),
    ("daemon.services.context_messages", "metadata_absolute_cap_enabled"),
    ("daemon.services.skill_identity_dedupe", "turn1_skill_dedup_enabled"),
    ("daemon.services.context_messages", "blueprint_scope_trim_enabled"),  # 7th
]

tree = os.path.realpath(sys.argv[1])
fail = 0
for modname, name in checks:
    ns: dict = {}
    try:
        exec(f"from {modname} import {name}", ns)
        fn = ns[name]
        path = os.path.realpath(sys.modules[modname].__file__ or "")
        ok_tree = path.startswith(tree + os.sep)
        print(f"IMPORT|{modname}|{name}|OK|tree_ok={ok_tree}|file={path}")
        if not ok_tree:
            fail += 1
    except Exception as exc:  # noqa: BLE001
        fail += 1
        print(f"IMPORT|{modname}|{name}|FAIL|{type(exc).__name__}: {exc}")

cm = os.path.realpath(sys.modules["daemon.services.context_messages"].__file__ or "")
print(f"CONTEXT_MESSAGES_FILE|{cm}")
print(f"VERDICT|{'ALL_OK' if fail == 0 else 'FAILURES'}|fail={fail}")
raise SystemExit(1 if fail else 0)
