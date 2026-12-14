#!/usr/bin/env python3
"""Proof pack for devv2-write-grant: empty developer[v2] tools.deny.

Run from the worktree root:
    /home/nea/ensemble-src/.venv/bin/python .agents/shared/planning/sonic-team/devv2-write-grant/proof/prove_grant.py
"""
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[6]
EVIDENCE_DIR = Path(__file__).resolve().parent.parent / "evidence"
BASE_REF = "c06dedc20"
AGENT = "developer[v2]"
META_REL = f"agents/{AGENT}/meta.json"


def run_git(*args):
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), *args],
        capture_output=True, text=True, check=False,
    )


sys.path.insert(0, str(REPO_ROOT))

import importlib

from daemon.tools._tool_registry import list_tools_by_category, scan_tools_for_full_docs
from daemon.tools.instance import resolve_tool_filter

mod = importlib.import_module("daemon.tools.filesystem")
objs = [
    v for v in vars(mod).values()
    if hasattr(v, "name") and getattr(v, "_tool_category", None) == "filesystem"
]
scan_tools_for_full_docs(objs)
cats = list_tools_by_category()
assert set(cats["filesystem"]) == {
    "edit_file", "glob_files", "grep_files", "list_directory", "read_file", "write_file"
}, cats["filesystem"]
assert len(cats["filesystem"]) == 6


def meta_tools(meta_dict):
    t = meta_dict.get("tools", {})
    return t.get("allow"), t.get("deny")


def resolve_for_text(text):
    d = json.loads(text)
    allow, deny = meta_tools(d)
    res = resolve_tool_filter(allow, deny, dict(cats))
    return set() if res is None else set(res)


base_res = run_git("show", f"{BASE_REF}:{META_REL}")
assert base_res.returncode == 0, base_res.stderr
base_set = resolve_for_text(base_res.stdout)

cur_text = (REPO_ROOT / META_REL).read_text()
cur_set = resolve_for_text(cur_text)

added = sorted(cur_set - base_set)
removed = sorted(base_set - cur_set)

setdiff_lines = []
setdiff_lines.append("=== DELIVERABLE 1: SET-DIFF (base-resolved vs patched-resolved) ===")
setdiff_lines.append(f"cats['filesystem'] = {cats['filesystem']}")
setdiff_lines.append(f"base resolved n={len(base_set)}")
setdiff_lines.append(f"patched resolved n={len(cur_set)}")
setdiff_lines.append(f"ADDED   = {added}")
setdiff_lines.append(f"REMOVED = {removed}")
setdiff_text = "\n".join(setdiff_lines) + "\n"

from daemon.tools.filesystem import edit_file, write_file

scratch_rel = "scratch_probe.txt"
scratch = REPO_ROOT / scratch_rel
if scratch.exists():
    scratch.unlink()
before_state = "ABSENT" if not scratch.exists() else repr(scratch.read_text())
wf_res = write_file.invoke({"content": "before-write-content\n", "path": scratch_rel, "workdir": str(REPO_ROOT)})
after_write = scratch.read_text() if scratch.exists() else "<ABSENT>"
ef_res = edit_file.invoke({
    "path": scratch_rel,
    "old_string": "before-write-content",
    "new_string": "after-edit-content",
    "workdir": str(REPO_ROOT),
})
after_edit = scratch.read_text() if scratch.exists() else "<ABSENT>"
scratch.unlink(missing_ok=True)
final_state = "ABSENT" if not scratch.exists() else repr(scratch.read_text())

realtools_lines = []
realtools_lines.append("=== DELIVERABLE 2: REAL write_file + edit_file ===")
realtools_lines.append(f"scratch path: {scratch}")
realtools_lines.append(f"before: {before_state}")
realtools_lines.append(f"write_file result: {wf_res}")
realtools_lines.append(f"after write_file content: {after_write!r}")
realtools_lines.append(f"edit_file result: {ef_res}")
realtools_lines.append(f"after edit_file content: {after_edit!r}")
realtools_lines.append(f"after delete: {final_state}")
realtools_text = "\n".join(realtools_lines) + "\n"

ref1 = write_file.invoke({"content": "x", "path": "../../tmp/escape.txt", "workdir": str(REPO_ROOT)})
ref2 = edit_file.invoke({
    "path": f"agents/{AGENT}/rule.md",
    "old_string": "x",
    "new_string": "y",
    "workdir": str(REPO_ROOT),
})
ref_lines = []
ref_lines.append("=== DELIVERABLE 3: REFUSALS ===")
ref_lines.append(f"out-of-scope: {ref1}")
ref_lines.append(f"prompt artifact: {ref2}")
refusals_text = "\n".join(ref_lines) + "\n"

agents_dir = REPO_ROOT / "agents"
changed = []
total = 0
diffs = []
for d in sorted(agents_dir.iterdir(), key=lambda p: p.name):
    if not d.is_dir():
        continue
    meta_path = d / "meta.json"
    if not meta_path.exists():
        continue
    total += 1
    rel = f"agents/{d.name}/meta.json"
    base_r = run_git("show", f"{BASE_REF}:{rel}")
    if base_r.returncode != 0:
        diffs.append(f"{rel}: base missing ({base_r.stderr.strip()})")
        continue
    base_d = json.loads(base_r.stdout)
    cur_d = json.loads(meta_path.read_text())
    base_tools = base_d.get("tools", {})
    cur_tools = cur_d.get("tools", {})
    if base_tools != cur_tools:
        changed.append(rel)
        diffs.append(f"{rel}:")
        diffs.append(f"  BASE:  {json.dumps(base_tools, sort_keys=True)}")
        diffs.append(f"  CUR:   {json.dumps(cur_tools, sort_keys=True)}")

census_lines = []
census_lines.append("=== DELIVERABLE 4: PER-AGENT CENSUS ===")
census_lines.append(f"total scanned: {total}")
census_lines.append(f"changed count: {len(changed)}")
census_lines.append(f"changed: {changed}")
if diffs:
    census_lines.append("DIFFS:")
    census_lines.extend(diffs)
else:
    census_lines.append("DIFFS: (none)")
census_text = "\n".join(census_lines) + "\n"

EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
(EVIDENCE_DIR / "01_set_diff.txt").write_text(setdiff_text)
(EVIDENCE_DIR / "02_real_tools.txt").write_text(realtools_text)
(EVIDENCE_DIR / "03_refusals.txt").write_text(refusals_text)
(EVIDENCE_DIR / "04_agent_census.txt").write_text(census_text)

print(setdiff_text)
print(realtools_text)
print(refusals_text)
print(census_text)
print("EVIDENCE WRITTEN:", EVIDENCE_DIR)
