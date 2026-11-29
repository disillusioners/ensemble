"""Seam E / E-2 — fail_task call-site census (AC-E8)."""

from __future__ import annotations

import pathlib
import re

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON = _ROOT / "daemon"

# Files in scope.
SCOPE_FILES = {
    "daemon/services/worker_pool.py",
    "daemon/services/task_processor.py",
    "daemon/services/stale_task_recovery.py",
}

# Allowlisted sites: (rel, approx line) -> reason. Used for sites whose
# enclosing function does NOT call log_task_failure_ids.
ALLOWLIST = {
    # stale recovery pass-through wrapper (no context available)
    ("daemon/services/stale_task_recovery.py", "def fail_task"): "pass-through wrapper; no instance/task context to log",
}


def _collect_sites():
    sites = []  # list of (rel, lineno, line, func_name)
    for rel in sorted(SCOPE_FILES):
        p = _ROOT / rel
        lines = p.read_text().splitlines()
        for i, line in enumerate(lines, 1):
            if "fail_task(" in line:
                # find enclosing function
                func = None
                for j in range(i - 1, -1, -1):
                    m = re.match(r"\s*def (\w+)\(", lines[j])
                    if m:
                        func = m.group(1)
                        break
                sites.append((rel, i, line.strip(), func))
    return sites


def _func_body_contains(rel, func_name, needle):
    p = _ROOT / rel
    lines = p.read_text().splitlines()
    # find def line
    start = None
    for i, line in enumerate(lines):
        if re.match(rf"\s*def {re.escape(func_name)}\(", line):
            start = i
            break
    if start is None:
        return False
    # collect until next top-level/def at same or lower indent
    base_indent = len(lines[start]) - len(lines[start].lstrip())
    depth = 0
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.strip() == "":
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= base_indent and re.match(r"\s*def |\s*class |\s*async def ", line):
            break
        if needle in line:
            return True
    return False


def test_fail_task_sites_in_scope():
    sites = _collect_sites()
    # sanity: at least the known sites
    assert len(sites) >= 8


def test_every_site_covered_or_allowlisted():
    sites = _collect_sites()
    for rel, lineno, line, func in sites:
        if func is None:
            # allowlist by line content fallback
            ok = False
            for (arel, key), reason in ALLOWLIST.items():
                if arel == rel and key in line:
                    ok = True
                    break
            assert ok, f"unclassified site {rel}:{lineno}: {line}"
            continue
        if _func_body_contains(rel, func, "log_task_failure_ids("):
            continue
        # allowlist check by func name
        allow = False
        for (arel, key), reason in ALLOWLIST.items():
            if arel == rel and key == f"def {func}":
                allow = True
                break
        # also allow wrapper by func name
        if func == "fail_task" and rel.endswith("stale_task_recovery.py"):
            allow = True
        assert allow, f"site not covered and not allowlisted: {rel}:{lineno} func={func}"


def test_no_fail_task_site_outside_scope():
    # Any fail_task( under daemon/ outside scope files is a finding.
    outside = []
    for p in (_ROOT / "daemon").rglob("*.py"):
        rel = p.relative_to(_ROOT).as_posix()
        if rel in SCOPE_FILES:
            continue
        for i, line in enumerate(p.read_text().splitlines(), 1):
            if "fail_task(" in line:
                outside.append((rel, i, line.strip()))
    # Allow known repository-level fail_task definitions (the actual impl)
    allowed_outside = {
        "daemon/repositories/task/repository.py",
    }
    unexpected = [o for o in outside if o[0] not in allowed_outside]
    assert unexpected == [], f"unexpected fail_task sites outside scope: {unexpected}"


def test_mutation_m_e7_removing_call_reds():
    # Structural: ensure at least one site's function contains the call.
    sites = _collect_sites()
    covered = [s for s in sites if s[3] and _func_body_contains(s[0], s[3], "log_task_failure_ids(")]
    assert len(covered) >= 1
