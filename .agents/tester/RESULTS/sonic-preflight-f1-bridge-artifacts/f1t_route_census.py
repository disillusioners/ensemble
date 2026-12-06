#!/usr/bin/env python3
"""Independent AST census of the spawn route (sonic-tester, commission sonic-preflight-f1-bridge).

Line-number-free on purpose: the pack's T5 leg pins 8 line numbers, which a
future re-merge could shift.  This census re-derives the ROUTE claim from the
AST alone:
  R1  every ``.spawn_instance(...)`` attribute call inside any ``async def``
      in daemon/ must live in ``spawn_instance_async`` (the facade's own
      no-hop branch) -- i.e. NO async call site reaches the sync spawn directly.
  R2  every ``.spawn_instance_async(...)`` call must be AWAITED.
  R3  the facade must be the only async def that calls it (no second route).
  R4  the facade must call ``asyncio.to_thread`` and must consult BOTH
      config-only predicates.
  R5  the facade must NOT swallow SonicPreflightError (no try/except around
      the await that catches it).
  R6  the 8 production call sites must each AWAIT the facade.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
failures: list[str] = []
notes: list[str] = []

sync_in_async = []      # (file, func, lineno)
async_calls = []        # (file, func, lineno, awaited)
facades = []

for py in sorted((ROOT / "daemon").rglob("*.py")):
    try:
        src = py.read_text(encoding="utf-8")
        tree = ast.parse(src)
    except Exception:
        continue
    for node in ast.walk(tree):
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        fn_src = ast.get_source_segment(src, node) or ""
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Call) or not isinstance(sub.func, ast.Attribute):
                continue
            if sub.func.attr == "spawn_instance":
                sync_in_async.append((py.relative_to(ROOT).as_posix(), node.name, sub.lineno))
            elif sub.func.attr == "spawn_instance_async":
                awaited = False
                for parent in ast.walk(node):
                    if isinstance(parent, ast.Await) and parent.value is sub:
                        awaited = True
                async_calls.append((py.relative_to(ROOT).as_posix(), node.name, sub.lineno, awaited))
        if node.name == "spawn_instance_async":
            facades.append((py.relative_to(ROOT).as_posix(), node.lineno, fn_src))

# R1
for f, fn, ln in sync_in_async:
    if fn != "spawn_instance_async":
        failures.append(f"R1: {f}:{ln} async fn '{fn}' calls .spawn_instance directly (on-loop route)")
notes.append(f"R1: .spawn_instance calls inside async defs = {sync_in_async}")

# R2
for f, fn, ln, awaited in async_calls:
    if not awaited:
        failures.append(f"R2: {f}:{ln} spawn_instance_async call is NOT awaited")
notes.append(f"R2: spawn_instance_async call sites = {[(f, ln, aw) for f, _, ln, aw in async_calls]}")

# R3
if len(facades) != 1:
    failures.append(f"R3: expected exactly ONE spawn_instance_async definition, found {len(facades)}")
notes.append(f"R3: facade definitions = {[(f, ln) for f, ln, _ in facades]}")

# R4 / R5
if facades:
    fpath, fln, fsrc = facades[0]
    for needle in ("asyncio.to_thread", "is_preflight_enabled", "is_preflight_agent"):
        if needle not in fsrc:
            failures.append(f"R4: facade body missing {needle}")
    if "except" in fsrc and "SonicPreflightError" in fsrc:
        failures.append("R5: facade catches SonicPreflightError (the refusal must propagate)")
    if not facades[0][2].count("self.spawn_instance(") >= 1:
        failures.append("R4: facade has no no-hop branch calling self.spawn_instance")

# R6 — the production call sites (8) must await the facade
EXPECTED_SITES = {
    "daemon/manager.py": 1,
    "daemon/tools/instance.py": 5,
    "daemon/routers/mappings.py": 1,
    "daemon/sources/adapters/slack/thread_manager.py": 1,
}
per_file: dict[str, int] = {}
for f, _fn, _ln, awaited in async_calls:
    if awaited:
        per_file[f] = per_file.get(f, 0) + 1
for f, want in EXPECTED_SITES.items():
    got = per_file.get(f, 0)
    if got != want:
        failures.append(f"R6: {f} awaits the facade {got}x, expected {want}x")
notes.append(f"R6: awaited facade calls per file = {per_file}")

for n in notes:
    print("NOTE " + n)
for f in failures:
    print("FAIL " + f)
print(f"RESULT: {'PASS' if not failures else 'FAIL'} ({len(failures)} failure(s))")
sys.exit(0 if not failures else 1)
