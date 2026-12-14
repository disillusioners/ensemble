"""Pin the developer[v2] vs base-developer write grant — deny divergence CLOSED.

AUTHORITY: Emperor decision 2026-12-14T02:12Z, verbatim quote: "Give it
write tools (edit_file + write_file)". Under that decision developer[v2]'s
``tools.deny`` was EMPTIED so ``edit_file`` / ``write_file`` became
operative (the runtime subtracts deny AFTER allow-category expansion —
deny wins, so a deny entry would silently revoke the grant).

SUPERSEDED 2026-12-14 (commission v2-parity-image-gen, Emperor decision
2026-12-14 via Ari front door): the deny divergence is now CLOSED — base
``developer`` was granted the SAME write tools (``deny == []``), so BOTH
twins carry the empty deny and the house invariant ``agents-01`` ("[v2] is
a clone of base; any tool/config difference is drift") holds FULLY again.
The previous "AUTHORIZED divergence ... v2-side only" framing recorded by
this module is superseded; the v2 legs below are unchanged and the base
leg now asserts the empty deny.
"""
from __future__ import annotations

import json
from pathlib import Path

AGENTS_DIR = Path(__file__).resolve().parents[3] / "agents"

#: the filesystem category's tool set (daemon/tools/filesystem.py, the six
#: @register_tool_category("filesystem") tools).
FS_TOOLS = {"list_directory", "read_file", "glob_files", "grep_files",
            "write_file", "edit_file"}
FS_WRITE_TOOLS = {"edit_file", "write_file"}


def _tools(agent: str) -> dict:
    """Read one agent's versioned meta.json tools block (deterministic)."""
    meta = json.loads((AGENTS_DIR / agent / "meta.json").read_text(encoding="utf-8"))
    return meta.get("tools", {}) or {}


def test_both_metas_exist_and_are_readable():
    """Parametrize leg: both metas must exist — the pin is meaningless if
    either side of the divergence disappears."""
    assert (AGENTS_DIR / "developer[v2]" / "meta.json").is_file(), (
        "developer[v2]/meta.json missing — the pinned divergence has no v2 side"
    )
    assert (AGENTS_DIR / "developer" / "meta.json").is_file(), (
        "developer/meta.json missing — the pinned divergence has no base side"
    )


def test_developer_v2_deny_is_empty():
    """THE operative condition, asserted directly: developer[v2] carries an
    EMPTY tools.deny (Emperor decision 2026-12-14T02:12Z — "Give it write
    tools (edit_file + write_file)"). Deny wins over allow, so any deny
    entry naming a write tool would silently revoke the grant."""
    assert _tools("developer[v2]").get("deny") == [], (
        "developer[v2] tools.deny must be [] — a non-empty deny reverts the "
        "AUTHORIZED write grant (Emperor decision 2026-12-14T02:12Z)"
    )


def test_developer_v2_write_grant_effective():
    """The grant must be EFFECTIVE, not just declared: expand the allow
    filesystem category to its tools and subtract deny (the same
    allow-expansion/deny-subtraction the runtime applies — deny wins), then
    assert both write tools survive."""
    tools = _tools("developer[v2]")
    allow = set(tools.get("allow") or [])
    deny = set(tools.get("deny") or [])
    effective = (FS_TOOLS if "filesystem" in allow else set()) - deny
    assert FS_WRITE_TOOLS <= effective, (
        "developer[v2] effective filesystem write grant must contain "
        "edit_file + write_file (allow carries filesystem, deny is empty)"
    )


def test_base_developer_deny_is_empty():
    """Base developer carries the SAME empty deny (the twins are identical):
    the Emperor decision 2026-12-14 via Ari front door (commission
    v2-parity-image-gen) granted write tools to BOTH developer twins, so
    the deny divergence is CLOSED — this leg records the closed state,
    not a v2-only deviation."""
    assert _tools("developer").get("deny") == [], (
        "base developer tools.deny must be [] — the deny divergence is "
        "CLOSED (twins identical; Emperor decision 2026-12-14 via Ari "
        "front door, commission v2-parity-image-gen)"
    )
