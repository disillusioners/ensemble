"""The ``futurer[consult]`` PROFILE contract pack — futurer overnight-sweep lane.

The futurer's overnight-sweep commission grants THREE read deltas on a
SECOND, NARROWER agent directory — ``agents/futurer[consult]/`` — and
NOTHING else:

  * **S1 — a read-only board grant**: ``board_list`` + ``board_get``, and
    NEVER ``board_create`` / ``board_update``;
  * **S2 — a read-only own-history grant**: the futurer's own past advice,
    read back off the board's append-only note timelines;
  * **S3 — a bounded read-only plane grant**: every plane READ verb,
    ENUMERATED BY NAME — never the bare ``"plane"`` category token, which
    would hand over the whole live surface INCLUDING its write verbs.

The BASE futurer grant (``agents/futurer/meta.json``) is BYTE-IDENTICAL
to what it was before the commission; this pack PROVES that here (the
resolved surface is recomputed with the same resolver the daemon uses
and is compared against the base's own numbers) rather than assuming it.

WHAT THIS PACK PINS
--------------------
  1. **The RESOLVED surface of the profile** — the allow-list AFTER
     ``expand_allow_for_innate_skills`` (the loader and the instance build
     both expand it), resolved against the REAL category map with
     ``daemon.tools.instance.resolve_tool_filter`` — the SAME resolver the
     daemon uses.
  2. **The reads PRESENT** — the two board readers, every enumerated plane
     read verb, and the own-history read — by NAME, never by category.
  3. **The writes ABSENT** — the board write arms, the operating-knowledge
     writers, every delegation verb, and every plane WRITE verb.
  4. **The board WRITE arms refuse for the futurer** even with the
     profile's deny list emptied — the body gate is the fence, not the
     deny list (S1 defense-in-depth).
  5. **The own-history tool is the ONLY tool its category contributes**,
     and the factory builds it for the consult profile ONLY — no other
     agent's tool list grows.
  6. **The BASE grant is untouched** — the base meta.json byte-identical
     and the base resolved surface unchanged.

MUTATION MATRIX
---------------
Every check above is a PURE checker over an in-memory profile.  Each leg
plants ONE defect into a COPY and proves its checker REDs.  A leg that
stays GREEN under its own counter-mutation is a FAIL — never a skip.  NO
repo byte is ever touched: the mutations live in memory only.

  ==================  ========================================  ===========
  leg                 defect planted                            target
  ==================  ========================================  ===========
  M1                  drop ``board_get`` from the allow         reads
  M2                  drop one plane read verb from the allow    reads
  M3                  drop ``futurer_history_read``             reads
  M4                  add ``board_create`` to the allow         writes
  M5                  add a plane WRITE verb to the allow       plane writes
  M6                  add ``pok_upsert`` to the allow           writes
  M7                  add ``spawn_instance`` to the allow       delegation
  M8                  swap in the BASE futurer's allow          no-silent-short
  ==================  ========================================  ===========
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

# ---------------------------------------------------------------------------
# Path constants — resolved against THIS file's own location (never a
# hard-coded host path), so the suite runs on a plain clone, inside a
# worktree, or in a scratch copy.
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO_ROOT / "agents"
PROFILE_DIR = AGENTS_DIR / "futurer[consult]"
PROFILE_META_PATH = PROFILE_DIR / "meta.json"
BASE_DIR = AGENTS_DIR / "futurer"
BASE_META_PATH = BASE_DIR / "meta.json"
BASELINE_PATH = AGENTS_DIR / ".prompt-artifacts.sha256"
PLANE_CATALOG_PATH = REPO_ROOT / "tests" / "fixtures" / "plane_catalog.json"

#: The tool the profile owns — the S2 delta.
HISTORY_TOOL = "futurer_history_read"

#: The tool the profile owns — the v0.33.8 delta (the consult's evidence
#: bundle read; the bundle rides the consult JOB ROW's metadata).
BUNDLE_TOOL = "futurer_bundle_read"

#: The category the S2 tool lives in.
HISTORY_CATEGORY = "futurer-history"

#: The S1 board READ arms — by name.
BOARD_READS: tuple[str, ...] = ("board_get", "board_list")

#: The board WRITE arms — by name.  Never in the profile's grant.
BOARD_WRITES: tuple[str, ...] = ("board_create", "board_update")

#: The operating-knowledge WRITERS — never in the profile's grant.
POK_WRITES: tuple[str, ...] = ("pok_upsert", "pok_gate_answer")

#: Every DELEGATION verb — never in the profile's grant.  The profile
#: carries NO delegation tool at all, which closes the delegation gap
#: structurally (plan G3 via the versioned-agent seam).
DELEGATION_TOOLS: tuple[str, ...] = (
    "spawn_instance",
    "send_message",
    "convene_council",
    "convene_council_with_skill",
    "spawn_councilor",
    "clear_councilor_errors",
)

#: The base futurer's resolved-surface numbers — recomputed here (not
#: imported) so the "the base grant is untouched" claim is PROVEN by this
#: pack, not assumed by it.
EXPECTED_BASE_RESOLVED_TOOLS = 53
EXPECTED_BASE_RESOLVED_READERS = 35
EXPECTED_BASE_MUTATORS = 18

#: The base futurer's MUTATORS (the 18 the base grant deliberately keeps).
BASE_MUTATORS: frozenset[str] = frozenset({
    "convene_council", "convene_council_with_skill",
    "send_message", "spawn_instance",
    "pok_upsert", "pok_gate_answer",
    "report_anomaly",
    "inner_soul",
    "todo_clear", "todo_graph_add_edge", "todo_graph_add_subtask",
    "todo_graph_create", "todo_graph_remove_edge",
    "todo_graph_remove_subtask", "todo_graph_update",
    "todo_graph_update_subtask", "todo_list_create", "todo_list_update",
})

#: The captured live plane catalog — the 177 verbs the daemon-side prefix
#: turns into ``plane_<verb>`` names.
PLANE_CATALOG_COUNT = 177

#: The read / write split the daemon itself computes (the resilience
#: layer's read/write patterns, reconciled against the captured catalog).
PLANE_READ_COUNT = 73
PLANE_WRITE_COUNT = 104


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _load(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _real_tool_categories() -> dict[str, list[str]]:
    """The REAL category -> tool-name map (the runtime's ownership map).

    Same construction as the base futurer's contract pack: the registry's
    OWN AST scan of ``CATEGORY_MODULES`` (which attributes every
    ``@tool``-decorated function — at ANY nesting depth, i.e. the
    FACTORY-created tools — to its REAL category) merged with the live
    registry map.  A pin built on the live map alone would resolve NO
    category in a unit environment (nothing has built an instance), so it
    would be VACUOUS.
    """
    from daemon.tools._tool_registry import (
        list_tools_by_category,
        scan_category_module_sources_by_category,
    )

    merged: dict[str, list[str]] = {
        category: sorted(tools)
        for category, tools in scan_category_module_sources_by_category().items()
    }
    for category, tools in list_tools_by_category().items():
        merged[category] = sorted(set(merged.get(category, [])) | set(tools))
    return merged


def _plane_verbs() -> tuple[list[str], list[str]]:
    """The live plane surface, split into READ and WRITE by the DAEMON.

    The split is NOT re-derived here: it comes from the daemon's own
    ``is_read_tool`` classifier with the plane server's own resilience
    config — the SAME code that filters the live surface for every agent
    that does not declare full access.  So this pack cannot disagree with
    the daemon about what a read verb is.
    """
    from daemon.mcp.builtin_servers.plane import PlaneServerDefinition
    from daemon.mcp.resilience import is_read_tool

    catalog = _load(PLANE_CATALOG_PATH)
    names = catalog["sorted_names"]
    assert len(names) == PLANE_CATALOG_COUNT, (
        f"the captured plane catalog carries {len(names)} verbs, expected "
        f"{PLANE_CATALOG_COUNT}"
    )
    config = PlaneServerDefinition().resilience_config
    reads: list[str] = []
    writes: list[str] = []
    for raw in names:
        exposed = f"plane_{raw}"
        if is_read_tool(exposed, config):
            reads.append(exposed)
        else:
            writes.append(exposed)
    assert len(reads) == PLANE_READ_COUNT, (
        f"the daemon classifies {len(reads)} plane verbs as reads, expected "
        f"{PLANE_READ_COUNT}"
    )
    assert len(writes) == PLANE_WRITE_COUNT, (
        f"the daemon classifies {len(writes)} plane verbs as writes, expected "
        f"{PLANE_WRITE_COUNT}"
    )
    return sorted(reads), sorted(writes)


# ---------------------------------------------------------------------------
# The in-memory fixture
# ---------------------------------------------------------------------------


class ProfileFixture:
    """Everything the contract checkers read, as an in-memory value.

    The checkers take a fixture (not the tree), which is what makes the
    mutation matrix real: a leg plants a defect into a COPY and proves
    the checker REDs.  No repo byte is ever written.
    """

    def __init__(self, meta: dict, *, categories: dict[str, list[str]] | None = None):
        self.meta = meta
        self.categories = categories if categories is not None else _real_tool_categories()
        self.plane_reads, self.plane_writes = _plane_verbs()

    # -- the resolved surface, the way the daemon resolves it --------------

    def resolved(self) -> set[str]:
        from daemon.tools.instance import (
            expand_allow_for_innate_skills,
            resolve_tool_filter,
        )

        tools = self.meta.get("tools") or {}
        effective = expand_allow_for_innate_skills(
            tools.get("allow"), self.meta.get("innate_skills")
        )
        resolved = resolve_tool_filter(
            allow=effective,
            deny=tools.get("deny"),
            tool_categories=self.categories,
        )
        assert resolved is not None, (
            "the profile's allow-list must resolve to a tool set (an empty "
            "allow-list would inherit the whole default universe)"
        )
        return set(resolved)

    @property
    def allow(self) -> list[str]:
        return list((self.meta.get("tools") or {}).get("allow") or [])

    @property
    def deny(self) -> list[str]:
        return list((self.meta.get("tools") or {}).get("deny") or [])

    def copy_with(self, meta: dict) -> "ProfileFixture":
        return ProfileFixture(copy.deepcopy(meta), categories=self.categories)


def _real_fixture() -> ProfileFixture:
    """The fixture read from the REAL tree."""
    return ProfileFixture(_load(PROFILE_META_PATH))


# ---------------------------------------------------------------------------
# The PURE checkers.  Each raises AssertionError with a human message.
# ---------------------------------------------------------------------------


def _check_reads_present(fx: ProfileFixture) -> None:
    """PIN 1 — every read the four deltas promise is PRESENT."""
    resolved = fx.resolved()
    expected = (
        set(BOARD_READS)
        | set(fx.plane_reads)
        | {HISTORY_TOOL, BUNDLE_TOOL}
    )
    missing = sorted(expected - resolved)
    assert not missing, (
        "the profile's resolved surface is missing a promised read: "
        f"{missing}"
    )


def _check_writes_absent(fx: ProfileFixture) -> None:
    """PIN 2 — no write arm, no delegation verb, no operating-knowledge writer."""
    resolved = fx.resolved()
    forbidden = (
        set(BOARD_WRITES)
        | set(POK_WRITES)
        | set(DELEGATION_TOOLS)
    )
    present = sorted(forbidden & resolved)
    assert not present, (
        "the profile's resolved surface carries a write arm it must not "
        f"have: {present}"
    )


def _check_plane_writes_absent(fx: ProfileFixture) -> None:
    """PIN 3 — every plane WRITE verb is absent, in the declaration AND in
    the resolved surface."""
    forbidden = set(fx.plane_writes)
    declared = sorted(forbidden & set(fx.allow))
    assert not declared, (
        "the profile's ALLOW list names a plane WRITE verb — the bounded "
        f"grant must enumerate the READ verbs only: {declared}"
    )
    resolved = fx.resolved()
    present = sorted(forbidden & resolved)
    assert not present, (
        "the profile's RESOLVED surface carries a plane WRITE verb: "
        f"{present}"
    )


def _check_no_bare_plane_token(fx: ProfileFixture) -> None:
    """PIN 4 — the bare ``"plane"`` category token is NEVER in the allow list.

    A bare ``"plane"`` token expands to the WHOLE live plane surface,
    including its write verbs — the exact leak the bounded grant exists
    to close.
    """
    assert "plane" not in fx.allow, (
        "the profile must not carry the bare 'plane' category token — it "
        "expands to the whole live surface including the write verbs"
    )


def _check_no_silent_base_fallback(fx: ProfileFixture) -> None:
    """PIN 5 — the profile does not resolve to the BASE grant.

    The versioned-agent seam falls back to the base meta silently when a
    tagged profile does not resolve (``daemon/tools/instance.py``: the
    ``registry.get_version`` miss falls through to ``get_resolved``) — the
    OPPOSITE of the intent.  So the profile's surface must carry the
    profile's reads AND must NOT carry the base's mutators.
    """
    resolved = fx.resolved()
    base_mutators = sorted(BASE_MUTATORS & resolved)
    assert not base_mutators, (
        "the profile's resolved surface carries the BASE futurer's "
        f"mutators — it fell back to the base grant: {base_mutators}"
    )
    # The narrowing is in AUTHORITY KIND, not in count: the profile's 73
    # enumerated plane reads are a widening in raw count, and the base's
    # 35 readers are simply not carried over.  So the proof that the
    # profile did NOT fall back is the MUTATOR count: the base grant keeps
    # 18 of them, the profile keeps ZERO.
    assert not (resolved & BASE_MUTATORS), (
        "the profile's resolved surface carries a mutator — the consult "
        "grant is read-only end to end"
    )


def _check_base_grant_untouched(fx: ProfileFixture) -> None:
    """PIN 6 — the BASE grant is unchanged: the base allow-list does not
    gain the profile's tools, and the base resolved surface keeps its own
    numbers."""
    base_meta = _load(BASE_META_PATH)
    base_allow = list((base_meta.get("tools") or {}).get("allow") or [])
    assert HISTORY_TOOL not in base_allow, (
        "the base futurer's allow-list must NOT name the history tool — "
        "the delta lives on the profile only"
    )
    assert HISTORY_CATEGORY not in base_allow, (
        "the base futurer's allow-list must NOT name the history category"
    )
    for read in BOARD_READS:
        assert read not in base_allow, (
            f"the base futurer's allow-list must NOT name {read!r} — the "
            "board read grant lives on the profile only"
        )
    base_fixture = ProfileFixture(base_meta, categories=fx.categories)
    base_resolved = base_fixture.resolved()
    assert len(base_resolved) == EXPECTED_BASE_RESOLVED_TOOLS, (
        "the base futurer's resolved surface must stay exactly "
        f"{EXPECTED_BASE_RESOLVED_TOOLS} tools; got {len(base_resolved)}"
    )
    assert HISTORY_TOOL not in base_resolved, (
        "the base futurer's resolved surface gained the history tool — "
        "the base grant must stay byte-identical"
    )
    readers = base_resolved - BASE_MUTATORS
    assert len(readers) == EXPECTED_BASE_RESOLVED_READERS, (
        "the base futurer's resolved surface must keep "
        f"{EXPECTED_BASE_RESOLVED_READERS} readers; got {len(readers)}"
    )


import re as _re

_READ_PREFIXES = ("get_", "list_", "retrieve_", "count_", "search_", "read_")
_WRITE_PREFIXES = ("create_", "update_", "delete_", "complete_", "attach_", "add_", "remove_")


def _check_plane_verbs_match_catalog(fx: ProfileFixture) -> None:
    """Y7 — the profile's plane_* verbs are read-only and catalog-backed.

    Every ``plane_*`` name in the profile exists in the captured Plane
    catalog (``tests/fixtures/plane_catalog.json`` ``sorted_names``) after
    stripping the ``plane_`` prefix; every name matches a read prefix;
    NO name matches a write prefix. The profile does NOT carry
    ``futurer_sweep_tick``.
    """
    import json

    catalog = json.loads(PLANE_CATALOG_PATH.read_text(encoding="utf-8"))
    sorted_names = set(catalog["sorted_names"])

    plane_names = [n for n in fx.allow if n.startswith("plane_")]
    for name in plane_names:
        raw = name[len("plane_"):]
        assert raw in sorted_names, (
            f"plane verb {name!r} is not in the captured Plane catalog"
        )
        assert any(raw.startswith(p) for p in _READ_PREFIXES), (
            f"plane verb {raw!r} does not match a read prefix"
        )
        assert not any(raw.startswith(p) for p in _WRITE_PREFIXES), (
            f"plane verb {raw!r} matches a write prefix"
        )
    assert "futurer_sweep_tick" not in fx.allow, (
        "the consult profile must not carry futurer_sweep_tick"
    )


def _check_profile_is_the_whole_grant(fx: ProfileFixture) -> None:
    """PIN 7 — the profile carries EXACTLY the four deltas and nothing else.

    The allow-list is the whole surface: every entry is a LITERAL tool
    name (never a category), and the set is exactly the two board reads,
    the own-history read, the own-bundle read (v0.33.8), and the
    enumerated plane reads.
    """
    expected = set(BOARD_READS) | set(fx.plane_reads) | {HISTORY_TOOL, BUNDLE_TOOL}
    declared = set(fx.allow)
    missing = sorted(expected - declared)
    extra = sorted(declared - expected)
    assert not missing, f"the profile's allow-list is missing a read: {missing}"
    assert not extra, (
        "the profile's allow-list carries something OUTSIDE the four "
        f"spec-mandated deltas: {extra}"
    )


def _check_no_delegation_tool_at_all(fx: ProfileFixture) -> None:
    """PIN 8 — the profile holds NO delegation tool, by any name.

    Not "the ones we know about": the delegation family is closed by the
    profile's own shape, so a future delegation verb cannot appear in
    the grant without breaking this pin.
    """
    resolved = fx.resolved()
    delegation = sorted(
        name
        for name in resolved
        if name.startswith(("spawn_", "send_", "convene_", "message_", "delegate_"))
    )
    assert not delegation, (
        "the profile's resolved surface carries a delegation verb: "
        f"{delegation}"
    )


# ---------------------------------------------------------------------------
# the checks that need the LIVE code (the body gates)
# ---------------------------------------------------------------------------


class _StubBoardService:
    """A board service stub that records whether it was REACHED."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def list_items(self, **kwargs):
        self.calls.append("list_items")
        return {"items": [], "count": 0, "has_more": False, "applied_limit": 50}

    def get_item(self, *, item_id):
        self.calls.append("get_item")
        return {"id": item_id}

    def create_item(self, **kwargs):
        self.calls.append("create_item")
        return {"id": "wi-created"}

    def update_item(self, **kwargs):
        self.calls.append("update_item")
        return {"id": "wi-updated"}


def _check_board_write_arms_refuse(fx: ProfileFixture) -> None:
    """PIN 9 — the board WRITE arms refuse for the futurer — EVEN WITH the
    profile's deny list emptied.

    This is the S1 defense-in-depth: the write arms are gated by the
    module's WRITE authority set, NOT by the profile's deny list.  A
    future deny-list edit therefore cannot leak a write.
    """
    from daemon.tools.board_tools import create_board_tools

    service = _StubBoardService()
    tools = {
        t.name: t
        for t in create_board_tools(
            service,
            current_instance_id="inst-consult",
            agent_id="futurer",
            agent_tag="consult",
        )
    }
    for name in BOARD_WRITES:
        result = tools[name].invoke(
            {"title": "x"} if name == "board_create" else {"id": "wi-abcdef12"}
        )
        assert isinstance(result, str), (name, result)
        assert result.startswith("ERROR:"), (name, result)
    assert "create_item" not in service.calls, (
        "the board create arm REACHED the service for the futurer"
    )
    assert "update_item" not in service.calls, (
        "the board update arm REACHED the service for the futurer"
    )
    # The READ arms DO reach the service for the consult profile.
    listed = tools["board_list"].invoke({})
    assert isinstance(listed, dict), listed
    assert "list_items" in service.calls, "the board read arm did not reach the service"


def _check_base_futurer_has_no_board_authority(fx: ProfileFixture) -> None:
    """PIN 10 — the BASE futurer holds NO board authority at all.

    The read grant is bound to the ``consult`` profile tag, so the base
    agent — which has no board grant in the first place — is refused even
    if it ever holds the tools.
    """
    from daemon.tools.board_tools import create_board_tools

    service = _StubBoardService()
    tools = {
        t.name: t
        for t in create_board_tools(
            service,
            current_instance_id="inst-base",
            agent_id="futurer",
            agent_tag=None,
        )
    }
    result = tools["board_list"].invoke({})
    assert isinstance(result, str), result
    assert result.startswith("ERROR:"), result
    assert "list_items" not in service.calls, (
        "the base futurer REACHED the board service — it holds no board "
        "authority"
    )


def _check_history_tool_is_consult_only(fx: ProfileFixture) -> None:
    """PIN 11 — the own-history tool is built for the CONSULT profile ONLY.

    The factory gate is what keeps the tool out of every other agent's
    tool list: a tool that is not in the list cannot be filtered into
    any agent's resolved surface.
    """
    from daemon.tools.futurer_history import create_futurer_history_tools

    service = _StubBoardService()
    consult = create_futurer_history_tools(
        service, current_instance_id="i", agent_id="futurer", agent_tag="consult"
    )
    assert [t.name for t in consult] == [HISTORY_TOOL], (
        "the consult profile must hold exactly the own-history read; got "
        f"{[t.name for t in consult]}"
    )
    base = create_futurer_history_tools(
        service, current_instance_id="i", agent_id="futurer", agent_tag=None
    )
    assert base == [], (
        "the BASE futurer must not be handed the own-history tool — the "
        "base grant stays byte-identical"
    )
    other = create_futurer_history_tools(
        service, current_instance_id="i", agent_id="worker", agent_tag=None
    )
    assert other == [], (
        "no other agent may be handed the own-history tool"
    )
    # The category contributes exactly ONE tool — there is no writer
    # sibling to inherit.
    assert fx.categories.get(HISTORY_CATEGORY) == [HISTORY_TOOL], (
        "the history category must carry EXACTLY the one read tool; got "
        f"{fx.categories.get(HISTORY_CATEGORY)}"
    )


def _check_history_tool_is_read_only(fx: ProfileFixture) -> None:
    """PIN 12 — the own-history tool has NO write path.

    The tool's whole surface is the one read; the module imports no
    mutating board operation, and the tool returns a payload (never a
    mutation).
    """
    from daemon.tools import futurer_history as module

    import re

    source = Path(module.__file__).read_text(encoding="utf-8")
    # Match CALLS on the mutating board operations, not the prose that
    # names them ("no curation, no deletion and no pin/unpin" is the
    # module's own README, not a write path).
    forbidden = re.compile(
        r"\.(create_item|update_item|_append_note|unpin|delete_item|pin)\s*\("
    )
    match = forbidden.search(source)
    assert match is None, (
        "the own-history module must carry no write path — it calls "
        f"{match.group(1)!r}"
    )
    # And it reads exactly ONE board operation.
    assert source.count(".list_items(") == 1, (
        "the own-history module must read the board through the ONE "
        "list operation"
    )


def _check_profile_resolves_in_the_registry(fx: ProfileFixture) -> None:
    """PIN 13 — the registry resolves the TAGGED profile, and the base is
    untouched.

    The tagged composite key is ``futurer[consult]``; an untagged
    ``futurer`` must still resolve to the BASE meta.  This is the seam
    the whole grant narrowing rides — a profile that does not resolve
    silently yields the base grant.
    """
    from daemon.registry import get_registry

    registry = get_registry()
    versioned = registry.get_version("futurer", "consult")
    assert versioned is not None, (
        "the registry did not resolve the 'consult' profile — the daemon "
        "would fall back to the base grant"
    )
    assert versioned.tools is not None, "the resolved profile carries no tools"
    assert list(versioned.tools.allow or []) == fx.allow, (
        "the registry's resolved profile allow-list differs from the "
        "committed meta.json"
    )
    base = registry.get_resolved("futurer")
    assert base is not None, "the registry did not resolve the base futurer"
    assert base.tools is not None
    assert list(base.tools.allow or []) == _load(BASE_META_PATH)["tools"]["allow"], (
        "the registry's resolved BASE allow-list differs from the committed "
        "base meta.json — the base grant moved"
    )


def _check_baseline_covers_the_profile(fx: ProfileFixture) -> None:
    """PIN 14 — the profile's DEPTH-2 artifacts are in the prompt-artifact
    baseline (the protection stamp)."""
    rows = {}
    for line in BASELINE_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, _, rel = line.partition("  ")
        rows[rel] = digest
    for artifact in ("soul.md", "rule.md", "workflow.md", "tools_note.md"):
        rel = f"agents/futurer[consult]/{artifact}"
        assert rel in rows, f"{rel} is missing from the prompt-artifact baseline"
        import hashlib

        actual = hashlib.sha256((PROFILE_DIR / artifact).read_bytes()).hexdigest()
        assert rows[rel] == actual, (
            f"the baseline row for {rel} is stale: baseline={rows[rel][:12]}... "
            f"current={actual[:12]}..."
        )


# ---------------------------------------------------------------------------
# the contract tests
# ---------------------------------------------------------------------------


class TestTheProfileGrant:
    def test_the_reads_are_present(self) -> None:
        _check_reads_present(_real_fixture())

    def test_the_writes_are_absent(self) -> None:
        _check_writes_absent(_real_fixture())

    def test_the_plane_writes_are_absent(self) -> None:
        _check_plane_writes_absent(_real_fixture())

    def test_no_bare_plane_token(self) -> None:
        _check_no_bare_plane_token(_real_fixture())

    def test_no_silent_base_fallback(self) -> None:
        _check_no_silent_base_fallback(_real_fixture())

    def test_the_grant_is_exactly_the_three_deltas(self) -> None:
        _check_profile_is_the_whole_grant(_real_fixture())

    def test_no_delegation_tool_at_all(self) -> None:
        _check_no_delegation_tool_at_all(_real_fixture())

    def test_y7_plane_verbs_match_catalog(self) -> None:
        fx = _real_fixture()
        _check_plane_verbs_match_catalog(fx)

    def test_the_base_grant_is_untouched(self) -> None:
        _check_base_grant_untouched(_real_fixture())

    def test_the_profile_resolves_in_the_registry(self) -> None:
        _check_profile_resolves_in_the_registry(_real_fixture())

    def test_the_baseline_covers_the_profile(self) -> None:
        _check_baseline_covers_the_profile(_real_fixture())


class TestTheBoardAuthoritySplit:
    def test_the_write_arms_refuse_for_the_futurer(self) -> None:
        _check_board_write_arms_refuse(_real_fixture())

    def test_the_base_futurer_has_no_board_authority(self) -> None:
        _check_base_futurer_has_no_board_authority(_real_fixture())


class TestTheHistoryTool:
    def test_it_is_built_for_the_consult_profile_only(self) -> None:
        _check_history_tool_is_consult_only(_real_fixture())

    def test_it_has_no_write_path(self) -> None:
        _check_history_tool_is_read_only(_real_fixture())


# ---------------------------------------------------------------------------
# the counter-mutation matrix — every leg plants ONE defect into an
# in-memory COPY and proves its checker REDs.  A leg that stays GREEN
# under its own counter-mutation is a FAIL.
# ---------------------------------------------------------------------------


def _mutate_allow(fx: ProfileFixture, mutation) -> ProfileFixture:
    meta = copy.deepcopy(fx.meta)
    mutation(meta)
    return ProfileFixture(meta, categories=fx.categories)


class TestTheMutationMatrix:
    def test_m1_dropping_a_board_read_reds(self) -> None:
        fx = _real_fixture()
        broken = _mutate_allow(fx, lambda m: m["tools"]["allow"].remove("board_get"))
        try:
            _check_reads_present(broken)
        except AssertionError:
            return
        raise AssertionError("M1: dropping board_get did NOT red the reads check")

    def test_m2_dropping_a_plane_read_reds(self) -> None:
        fx = _real_fixture()
        victim = fx.plane_reads[0]

        def _drop(meta):
            meta["tools"]["allow"].remove(victim)

        broken = _mutate_allow(fx, _drop)
        try:
            _check_reads_present(broken)
        except AssertionError:
            return
        raise AssertionError(
            f"M2: dropping the plane read {victim!r} did NOT red the reads check"
        )

    def test_m3_dropping_the_history_read_reds(self) -> None:
        fx = _real_fixture()
        broken = _mutate_allow(
            fx, lambda m: m["tools"]["allow"].remove(HISTORY_TOOL)
        )
        try:
            _check_reads_present(broken)
        except AssertionError:
            return
        raise AssertionError(
            "M3: dropping the own-history read did NOT red the reads check"
        )

    def test_m4_adding_a_board_write_reds(self) -> None:
        fx = _real_fixture()

        def _add(meta):
            meta["tools"]["allow"].append("board_create")
            meta["tools"]["deny"] = [
                d for d in meta["tools"]["deny"] if d != "board_create"
            ]

        broken = _mutate_allow(fx, _add)
        try:
            _check_writes_absent(broken)
        except AssertionError:
            return
        raise AssertionError(
            "M4: adding board_create did NOT red the writes check"
        )

    def test_m5_adding_a_plane_write_reds(self) -> None:
        fx = _real_fixture()
        victim = fx.plane_writes[0]

        def _add(meta):
            meta["tools"]["allow"].append(victim)
            meta["tools"]["deny"] = [
                d for d in meta["tools"]["deny"] if d != victim
            ]

        broken = _mutate_allow(fx, _add)
        try:
            _check_plane_writes_absent(broken)
        except AssertionError:
            return
        raise AssertionError(
            f"M5: adding the plane write {victim!r} did NOT red the plane check"
        )

    def test_m6_adding_a_pok_write_reds(self) -> None:
        fx = _real_fixture()

        def _add(meta):
            meta["tools"]["allow"].append("pok_upsert")
            meta["tools"]["deny"] = [
                d for d in meta["tools"]["deny"] if d != "pok_upsert"
            ]

        broken = _mutate_allow(fx, _add)
        try:
            _check_writes_absent(broken)
        except AssertionError:
            return
        raise AssertionError(
            "M6: adding pok_upsert did NOT red the writes check"
        )

    def test_m7_adding_a_delegation_tool_reds(self) -> None:
        fx = _real_fixture()

        def _add(meta):
            meta["tools"]["allow"].append("spawn_instance")
            meta["tools"]["deny"] = [
                d for d in meta["tools"]["deny"] if d != "spawn_instance"
            ]

        broken = _mutate_allow(fx, _add)
        try:
            _check_no_delegation_tool_at_all(broken)
        except AssertionError:
            return
        raise AssertionError(
            "M7: adding spawn_instance did NOT red the delegation check"
        )

    def test_m8_swapping_in_the_base_grant_reds(self) -> None:
        fx = _real_fixture()
        base_meta = _load(BASE_META_PATH)
        broken = ProfileFixture(copy.deepcopy(base_meta), categories=fx.categories)
        try:
            _check_reads_present(broken)
        except AssertionError:
            return
        raise AssertionError(
            "M8: the base grant did NOT red the reads check — the "
            "no-silent-short pin is a tautology"
        )

    def test_m_y7_adding_a_plane_write_verb_reds(self) -> None:
        fx = _real_fixture()

        def _add(meta):
            meta["tools"]["allow"].append("plane_create_label")

        broken = _mutate_allow(fx, _add)
        try:
            _check_plane_verbs_match_catalog(broken)
        except AssertionError:
            return
        raise AssertionError(
            "Y7: adding plane_create_label did NOT red the verb pin"
        )
