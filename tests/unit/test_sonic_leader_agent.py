"""Census pins for the sonic-leader agent definition (roster v1.1.4).

Commission 2026-11-20 — add the EXISTING ``maintenancer`` agent to
sonic-leader's team roster.

Commission 2026-12-21 — append the NEW ``ba`` (business analyst) agent
AFTER ``maintenancer``.  Append-only: the roster's LAST row moves, the
historical rows never reorder.

Commission 2026-12-22 — insert the NEW ``futurer`` agent IMMEDIATELY
BEFORE ``ba``.  The historical append-only convention is deliberately
BROKEN for this lane: the "futurer before ba" ordering WINS, and ``ba``
STAYS the tail member (the roster's LAST row is unchanged).

Commission 2026-12-26 — the bounded self-edit grant (sonic-filetools):
``tools.deny`` shrinks ``["edit_file", "write_file", "image_save"]`` ->
``["image_save"]`` so sonic-leader HOLDS ``write_file`` / ``edit_file``
under the BOUNDED SELF-EDIT POLICY (rule §15 of its rule.md — policy, not
mechanism).  ``tools.allow`` (``bash`` INCLUDED), ``team_members`` and
every other meta field stay BYTE-IDENTICAL: the bash allowance is the
pre-existing read-only verification instrument (user ruling 2026-12-26:
"Sonic keep the shell.").  The grant lands WITH its verification policy:
a sonic-tester child runs the targeted tests after ANY self-edit, a
sonic-reviewer pass is required above the trivial threshold.

House precedent (commit ``35d638662``): a roster change bumps the agent's
``meta.json`` ``version`` and the roster in ONE commit.  This module owns
the ``meta.json`` half; the prompt half (``rule.md`` / ``workflow.md`` /
``tools_note.md``) is a SIBLING module's job — it carries the ``ba``
delegation doctrine — and is deliberately NOT touched here (those files
are sealed prompt artifacts).

What is pinned here:

1. The EXACT roster of ``agents/sonic-leader/meta.json`` — nine members,
   ``maintenancer`` appended AFTER ``devops``, ``futurer`` inserted
   IMMEDIATELY BEFORE ``ba`` and ``ba`` appended after ``maintenancer``
   (the house ordering rule: new members are appended, never reordered —
   except this lane's deliberate "futurer before ba" insertion).
2. Registry discovery — the REAL ``agents/`` tree (via ``get_registry()``,
   which loads ``daemon/registry.py``'s repo-root ``agents/`` directory)
   exposes that exact roster, and every rostered member is a REAL,
   discoverable agent (a roster entry pointing at a non-existent agent
   would be a dead roster row).
3. BEHAVIOR — the production spawn-authorization gate
   ``daemon.tools._auth._check_team_membership`` allows
   ``("sonic-leader", "maintenancer")`` and DENIES a non-member
   (``("sonic-leader", "leader")``).  The negative control matters: a gate
   that allows EVERYTHING would pass a positive-only pin.

The meta.json roster pins and the behavioral pins are independent: the
behavioral leg reads the registry (which reads meta.json), so removing
a roster member from meta.json turns BOTH RED — the counter-mutation
proof for this file.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SONIC_LEADER_DIR = REPO_ROOT / "agents" / "sonic-leader"
SONIC_LEADER_META = SONIC_LEADER_DIR / "meta.json"
MAINTENANCER_DIR = REPO_ROOT / "agents" / "maintenancer"
MAINTENANCER_META = MAINTENANCER_DIR / "meta.json"

# The EXACT roster sonic-leader must carry (meta.json "version": "1.1.4").
# Order is part of the contract: house precedent appends new members AFTER
# the existing ones (never reorders the roster) — except the 2026-12-22
# lane, which INSERTS ``futurer`` immediately before the tail member.
EXPECTED_TEAM_MEMBERS = [
    "sonic-developer",
    "sonic-coder",
    "sonic-reviewer",
    "sonic-tester",
    "giter",
    "devops",
    "maintenancer",
    "futurer",
    "ba",
]

# The agent the 2026-11-20 commission ADDED to the roster (historical leg).
ADDED_MEMBER = "maintenancer"

# The agent the 2026-12-21 commission APPENDED LAST (the `ba` business
# analyst).  Append-only: it lands AFTER ``maintenancer``, so the roster's
# last row moved — the earlier rows keep their relative order.
TAIL_MEMBER = "ba"

# The agent the 2026-12-22 commission INSERTED IMMEDIATELY BEFORE the tail
# member (``futurer``) — the historical append-only convention is
# deliberately BROKEN for this lane ("futurer before ba" WINS).  ``ba``
# STAYS the tail member; the row before it is now ``futurer``.
PRE_TAIL_MEMBER = "futurer"

# A real agent that is NOT on sonic-leader's roster — the negative control
# for the authorization gate.  "leader" is a distinct agent (agents/leader),
# NOT "sonic-leader", so it must stay outside the roster.
NON_MEMBER_CONTROL = "leader"


def _load_meta(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


# =============================================================================
# 1. meta.json — the roster itself
# =============================================================================


class TestSonicLeaderMetaJsonRoster:
    """The meta.json roster pins (the census of record)."""

    def test_meta_json_exists_and_parses(self) -> None:
        """agents/sonic-leader/meta.json exists and is a JSON object."""
        assert SONIC_LEADER_META.exists(), (
            f"meta.json not found at {SONIC_LEADER_META}"
        )
        meta = _load_meta(SONIC_LEADER_META)
        assert isinstance(meta, dict)

    def test_agent_id_is_sonic_leader(self) -> None:
        """The meta's id must match the directory name (registry identity)."""
        assert _load_meta(SONIC_LEADER_META).get("id") == "sonic-leader"

    def test_version_is_1_1_4(self) -> None:
        """The roster change bumps the meta version 1.1.3 -> 1.1.4.

        House precedent: commit 35d638662 bumped version + roster in ONE
        commit, so the version bump is part of the roster contract.
        """
        assert _load_meta(SONIC_LEADER_META).get("version") == "1.1.4"

    def test_team_members_exact_set(self) -> None:
        """The roster is EXACTLY the nine expected members, in order."""
        team = _load_meta(SONIC_LEADER_META).get("team_members")
        assert isinstance(team, list), f"team_members must be a list, got {type(team)}"
        assert team == EXPECTED_TEAM_MEMBERS, (
            f"sonic-leader.team_members mismatch: got {team}, "
            f"expected {EXPECTED_TEAM_MEMBERS}"
        )

    def test_maintenancer_still_immediately_after_devops(self) -> None:
        """maintenancer is present and STILL sits immediately after devops.

        The 2026-12-21 append moved the roster's LAST row; it must not
        shuffle the historical rows.
        """
        team = _load_meta(SONIC_LEADER_META).get("team_members") or []
        assert ADDED_MEMBER in team, (
            f"{ADDED_MEMBER!r} must be on sonic-leader's roster; got {team}"
        )
        assert team.index(ADDED_MEMBER) == team.index("devops") + 1, (
            f"{ADDED_MEMBER!r} must stay immediately after 'devops'; got {team}"
        )

    def test_tail_member_appended_last(self) -> None:
        """The tail member `ba` is LAST and sits right after `futurer`.

        The 2026-12-22 lane inserted ``futurer`` IMMEDIATELY BEFORE the
        tail member, so the row before ``ba`` is now ``futurer`` (NOT
        ``maintenancer``); ``ba`` stays the LAST row and the historical
        rows keep their relative order.
        """
        team = _load_meta(SONIC_LEADER_META).get("team_members") or []
        assert TAIL_MEMBER in team, (
            f"{TAIL_MEMBER!r} must be on sonic-leader's roster; got {team}"
        )
        assert team.index(TAIL_MEMBER) == len(team) - 1, (
            f"{TAIL_MEMBER!r} must be APPENDED (last); got {team}"
        )
        assert team[-2] == PRE_TAIL_MEMBER, (
            f"the member before {TAIL_MEMBER!r} must be "
            f"{PRE_TAIL_MEMBER!r}; got {team}"
        )

    def test_roster_has_no_duplicates(self) -> None:
        """A duplicated roster row is a malformed roster (set != list)."""
        team = _load_meta(SONIC_LEADER_META).get("team_members") or []
        assert len(team) == len(set(team)), f"duplicate roster rows: {team}"

    def test_maintenancer_own_roster_unchanged(self) -> None:
        """agents/maintenancer/** is OUT OF SCOPE for this commission.

        The maintenancer keeps its own team (explorer/worker/coder) — this
        commission only adds the agent to sonic-leader's roster.
        """
        team = _load_meta(MAINTENANCER_META).get("team_members")
        assert team == ["explorer", "worker", "coder"], (
            f"maintenancer's own roster must stay unchanged; got {team}"
        )


# =============================================================================
# 2. Registry discovery — the REAL agents/ tree
# =============================================================================


class TestSonicLeaderRegistryDiscovery:
    """Discovery legs against the REAL agents/ tree (not a fixture)."""

    def _registry(self):
        from daemon.registry import get_registry

        return get_registry()

    def test_sonic_leader_discovered(self) -> None:
        """sonic-leader is discovered by the real registry."""
        assert self._registry().exists("sonic-leader"), (
            "sonic-leader should be discovered in the real agents/ tree"
        )

    def test_maintenancer_is_a_real_discoverable_agent(self) -> None:
        """A roster row must point at a REAL agent (no dead roster rows)."""
        registry = self._registry()
        assert registry.exists(ADDED_MEMBER), (
            f"{ADDED_MEMBER!r} must exist in the real agents/ tree — "
            "a roster entry pointing at a missing agent is a dead row"
        )
        meta = registry.get(ADDED_MEMBER)
        assert meta is not None
        assert meta.id == ADDED_MEMBER

    def test_tail_member_is_a_real_discoverable_agent(self) -> None:
        """The appended tail member `ba` must be a REAL agent too.

        Same dead-row contract as the historical leg: the `ba` agent
        itself lands in a SIBLING module of the same commission, so this
        leg is RED until that module merges.
        """
        registry = self._registry()
        assert registry.exists(TAIL_MEMBER), (
            f"{TAIL_MEMBER!r} must exist in the real agents/ tree — "
            "a roster entry pointing at a missing agent is a dead row"
        )
        meta = registry.get(TAIL_MEMBER)
        assert meta is not None
        assert meta.id == TAIL_MEMBER

    def test_registry_roster_matches_meta_json_exactly(self) -> None:
        """The registry-parsed roster equals the meta.json roster exactly."""
        meta = self._registry().get("sonic-leader")
        assert meta is not None, "sonic-leader must be retrievable from the registry"
        assert list(meta.team_members or []) == EXPECTED_TEAM_MEMBERS, (
            f"registry roster mismatch: got {meta.team_members}, "
            f"expected {EXPECTED_TEAM_MEMBERS}"
        )

    def test_registry_roster_contains_maintenancer(self) -> None:
        """The registry roster carries maintenancer (set-level, order-free)."""
        meta = self._registry().get("sonic-leader")
        assert meta is not None
        assert ADDED_MEMBER in set(meta.team_members or []), (
            f"{ADDED_MEMBER!r} must be on the registry roster; "
            f"got {meta.team_members}"
        )


# =============================================================================
# 3. Behavioral — the production spawn-authorization gate
# =============================================================================


class TestSonicLeaderTeamMembershipBehavior:
    """Behavioral legs through ``daemon.tools._auth._check_team_membership``."""

    def test_maintenancer_spawn_is_authorized(self) -> None:
        """("sonic-leader", "maintenancer") is ALLOWED (returns None)."""
        from daemon.tools._auth import _check_team_membership

        err = _check_team_membership("sonic-leader", ADDED_MEMBER)
        assert err is None, (
            f"sonic-leader must be allowed to spawn {ADDED_MEMBER!r}; got: {err}"
        )

    @pytest.mark.parametrize("member", EXPECTED_TEAM_MEMBERS)
    def test_every_roster_member_is_authorized(self, member: str) -> None:
        """Every member of the pinned roster is an authorized spawn target."""
        from daemon.tools._auth import _check_team_membership

        err = _check_team_membership("sonic-leader", member)
        assert err is None, (
            f"sonic-leader must be allowed to spawn {member!r}; got: {err}"
        )

    def test_non_member_target_is_denied(self) -> None:
        """NEGATIVE CONTROL — a non-member is denied with an error string."""
        from daemon.tools._auth import _check_team_membership

        err = _check_team_membership("sonic-leader", NON_MEMBER_CONTROL)
        assert err is not None, (
            f"sonic-leader must NOT be allowed to spawn "
            f"{NON_MEMBER_CONTROL!r} (not on the roster)"
        )
        assert isinstance(err, str) and err.strip(), (
            f"denial must carry a human-readable error string; got {err!r}"
        )

    def test_maintenancer_is_not_a_leader_escape_hatch_removal(self) -> None:
        """The roster grew — the pre-existing members all stay spawnable.

        Guards against a 'roster rewrite' that silently drops an earlier
        member while adding maintenancer.
        """
        from daemon.tools._auth import _check_team_membership

        for member in ("sonic-developer", "sonic-coder", "sonic-reviewer",
                        "sonic-tester", "giter", "devops"):
            err = _check_team_membership("sonic-leader", member)
            assert err is None, (
                f"pre-existing roster member {member!r} must stay spawnable; got: {err}"
            )


# =============================================================================
# 4. The 2026-12-26 bounded self-edit grant — tools.deny + resolved surface
# =============================================================================

# The EXACT frozen allow list (byte-identical to the tip; `bash` INCLUDED —
# the user's ruling of 2026-12-26: "Sonic keep the shell.").  Order is part of the pin.
EXPECTED_TOOLS_ALLOW = [
    "instance", "bash", "filesystem", "time", "self", "help",
    "context", "shared_meta_kv", "midflight", "knowledge", "image",
    "job_pause", "job_resume", "pok", "nest-report", "guidelines",
    "room",
]

# The EXACT deny list after the grant: image_save stays denied (no file
# tooling needs it); edit_file / write_file are UN-DENIED and held under
# the bounded self-edit policy (rule §15).
EXPECTED_TOOLS_DENY = ["image_save"]

# The filesystem category's resolved tool names (daemon/tools/filesystem.py).
FILESYSTEM_TOOLS = {
    "list_directory", "read_file", "glob_files", "write_file",
    "grep_files", "edit_file",
}


class TestSonicLeaderToolsDenyGrant:
    """The 2026-12-26 bounded self-edit grant — meta.json pins."""

    def test_tools_deny_is_image_save_only(self) -> None:
        """tools.deny is EXACTLY ["image_save"] (edit_file/write_file held)."""
        tools = _load_meta(SONIC_LEADER_META).get("tools") or {}
        deny = tools.get("deny")
        assert deny == EXPECTED_TOOLS_DENY, (
            f"sonic-leader.tools.deny mismatch: got {deny}, "
            f"expected {EXPECTED_TOOLS_DENY} (the bounded self-edit grant: "
            "edit_file/write_file held, image_save stays denied)"
        )

    def test_tools_allow_byte_identical_bash_included(self) -> None:
        """tools.allow is byte-identical — `bash` INCLUDED (keep the shell)."""
        tools = _load_meta(SONIC_LEADER_META).get("tools") or {}
        allow = tools.get("allow")
        assert allow == EXPECTED_TOOLS_ALLOW, (
            f"sonic-leader.tools.allow drifted: got {allow}, "
            f"expected {EXPECTED_TOOLS_ALLOW}"
        )
        assert "bash" in allow, "the bash allowance must stay (user ruling: keep the shell)"

    def test_other_meta_fields_untouched(self) -> None:
        """version / id / team_members are byte-identical to the roster tip."""
        meta = _load_meta(SONIC_LEADER_META)
        assert meta.get("version") == "1.1.4"
        assert meta.get("id") == "sonic-leader"
        assert meta.get("team_members") == EXPECTED_TEAM_MEMBERS


class TestSonicLeaderResolvedToolSurface:
    """Behavioral legs through the daemon's tool-filter resolver.

    Mirrors tests/unit/agents/test_adaptive_team.py: the resolved set is
    built from the REAL tool registry (list_tools_by_category +
    scan_category_module_sources_by_category) via
    daemon.tools.instance.resolve_tool_filter.
    """

    def _resolved(self) -> set:
        from daemon.tools._tool_registry import (
            list_tools_by_category,
            scan_category_module_sources_by_category,
        )
        from daemon.tools.instance import resolve_tool_filter

        merged = {
            c: sorted(t)
            for c, t in scan_category_module_sources_by_category().items()
        }
        for c, ts in list_tools_by_category().items():
            merged[c] = sorted(set(merged.get(c, [])) | set(ts))
        tools = _load_meta(SONIC_LEADER_META).get("tools") or {}
        resolved = resolve_tool_filter(
            allow=tools.get("allow"),
            deny=tools.get("deny"),
            tool_categories=merged,
        )
        return resolved or set()

    def test_write_and_edit_and_read_trio_resolved(self) -> None:
        """The filesystem surface resolves read + write + edit + search."""
        resolved = self._resolved()
        missing = FILESYSTEM_TOOLS - resolved
        assert not missing, (
            f"sonic-leader's resolved tool set must carry the full filesystem "
            f"surface after the grant; missing {sorted(missing)}"
        )

    def test_bash_still_resolved(self) -> None:
        """`bash` is STILL resolved — the shell stays (user ruling 2026-12-26)."""
        assert "bash" in self._resolved()

    def test_image_save_still_denied(self) -> None:
        """`image_save` stays denied — viewing is not authoring."""
        assert "image_save" not in self._resolved()

    def test_no_shell_or_service_exec_tool_beyond_bash(self) -> None:
        """No proc_*/service_* execution tool is resolved.

        The ONLY command-execution instrument is the pre-existing `bash`
        category (byte-identical to the tip); the `proc` / `service`
        categories are NOT in the allow set, so none of their tools may
        appear in the resolved set.
        """
        resolved = self._resolved()
        exec_shaped = sorted(t for t in resolved if t.startswith(("proc_", "service_")))
        assert exec_shaped == [], (
            f"no proc/service tool may resolve for sonic-leader; got {exec_shaped}"
        )

    def test_grant_is_not_a_sideways_expansion(self) -> None:
        """Every resolved tool belongs to a HELD category's known surface.

        The grant must not have widened sonic-leader's surface beyond the
        held categories — pinning against a stray allow entry.
        """
        tools = _load_meta(SONIC_LEADER_META).get("tools") or {}
        assert set(tools.get("allow") or []) == set(EXPECTED_TOOLS_ALLOW)
        assert set(tools.get("deny") or []) == set(EXPECTED_TOOLS_DENY)


# ---------------------------------------------------------------------------
# 2026-12-26 (mutation m6): self-edit policy text must contain NO "pending".
# Scope: Rule 15 of sonic-leader/rule.md (from "15. **Bounded self-edit"
# to the next "## " heading) plus belief 6 of sonic-leader/soul.md (from
# "6. **Lightweight by design." to the next "## " heading). An unrelated
# legitimate "pending" elsewhere cannot false-red.
# ---------------------------------------------------------------------------


def _sonic_self_edit_policy_text() -> str:
    parts: list[str] = []
    rule_path = SONIC_LEADER_DIR / "rule.md"
    text = rule_path.read_text(encoding="utf-8")
    idx = text.find("15. **Bounded self-edit")
    if idx >= 0:
        rest = text[idx:]
        nxt = rest.find("\n## ", len("15. **Bounded self-edit"))
        parts.append(rest if nxt < 0 else rest[:nxt])
    soul_path = SONIC_LEADER_DIR / "soul.md"
    text = soul_path.read_text(encoding="utf-8")
    idx = text.find("6. **Lightweight by design.")
    if idx >= 0:
        rest = text[idx:]
        nxt = rest.find("\n## ", len("6. **Lightweight by design."))
        parts.append(rest if nxt < 0 else rest[:nxt])
    return "\n".join(parts)


def test_sonic_self_edit_policy_no_pending():
    policy = _sonic_self_edit_policy_text()
    assert "pending" not in policy.lower(), (
        "sonic-leader self-edit policy must contain no 'pending'"
    )
