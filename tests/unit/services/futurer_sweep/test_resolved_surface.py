"""S7 — resolved-surface proof for the futurer overnight-sweep lane.

Proves the consult profile's grants on the RESOLVED surface (never on the
declaration). See plan §7.4 / §6.1 (T5) / SUCCESS CRITERIA 9-11.

Mechanism (b): drives the REAL ``create_instance_tools`` closure on a real
file-backed SQLite engine with real manager seams (board service mounted),
plus ``resolve_tool_filter`` over the real category source scan and the
captured Plane catalog (``tests/fixtures/plane_catalog.json``) as the
``all_tool_names`` universe for the live-only plane surface. No daemon boot,
no live daemon contact.
"""
import sys

sys.dont_write_bytecode = True

import json
import pathlib
from unittest.mock import AsyncMock, MagicMock

import pytest

# ---------------------------------------------------------------------------
# Path constants — resolved against THIS file's own location (never a
# hard-coded host path), so the suite runs on a plain clone, inside a
# worktree, or in a scratch copy.
# ---------------------------------------------------------------------------
WT = pathlib.Path(__file__).resolve().parents[4]
AGENTS_DIR = WT / "agents"
CATALOG_PATH = WT / "tests" / "fixtures" / "plane_catalog.json"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def registry():
    from daemon.registry import AgentRegistry

    import daemon.registry as regmod

    r = AgentRegistry(AGENTS_DIR)
    r.discover()
    regmod._registry = r
    return r


@pytest.fixture(scope="module")
def manager_with_board(tmp_path_factory):
    import daemon.constants as dc
    from daemon.models.board import BoardItem  # noqa: F401 - register table
    from daemon.repositories.project.repository import SQLModelProjectRepository
    from daemon.services.board_service import BoardService
    from sqlmodel import SQLModel
    from tests.helpers.room_harness import make_room_engine

    tmp = tmp_path_factory.mktemp("s7")
    eng = make_room_engine(tmp, "s7.db")
    SQLModel.metadata.create_all(eng)

    proj_repo = SQLModelProjectRepository(eng)
    sid = proj_repo.ensure_system_default_project()
    dc.SYSTEM_DEFAULT_PROJECT_ID = sid

    bs = BoardService(engine=eng)

    mgr = MagicMock()
    mgr._board_service = bs
    # make the read-only property resolve
    mgr.board_service = bs
    for attr in (
        "_instance_repository",
        "_project_repository",
        "_mcp_service",
        "_job_queue_service",
        "_job_queue_mgmt_service",
        "_dead_letter_service",
        "_mission_resolver",
        "_task_repo",
        "_watcher_repo",
    ):
        setattr(mgr, attr, None)
    # G1 (v0.33.8): the job-queue REPOSITORY seam the futurer consult's
    # bundle read is mounted through — the same seam shape the REAL
    # manager exposes via its ``job_queue_repository`` property (F6).
    # Mounted HERE ONLY (the fixture), never in a test body.
    from daemon.repositories.job_queue.repository import JobRepository

    mgr.job_queue_repository = JobRepository(eng)
    mgr.ensure_mcp_preloaded = AsyncMock()
    mgr.config.limits.max_children_per_instance = 0
    mgr.config.llm.allowed_models = ["vision"]
    ls = MagicMock()
    ls._format_model_fallback_notice = lambda *a, **k: ""
    mgr._lifecycle_service = ls
    return mgr


@pytest.fixture(scope="module")
def plane_catalog():
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def plane_universe(plane_catalog):
    return {"plane_" + n for n in plane_catalog["sorted_names"]}


@pytest.fixture(scope="module")
def real_categories():
    from tests.unit.agents.test_futurer_agent import _real_tool_categories

    return _real_tool_categories()


@pytest.fixture(scope="module")
def consult_meta(registry):
    return registry.get_version("futurer", "consult")


@pytest.fixture(scope="module")
def base_meta(registry):
    return registry.get_resolved("futurer")


def _resolved(meta, categories, all_tool_names):
    from daemon.tools.instance import expand_allow_for_innate_skills, resolve_tool_filter

    effective = expand_allow_for_innate_skills(meta.tools.allow, meta.innate_skills)
    return resolve_tool_filter(
        allow=effective,
        deny=meta.tools.deny,
        tool_categories={k: list(v) for k, v in categories.items()},
        all_tool_names=all_tool_names,
    )


# ---------------------------------------------------------------------------
# L1 — consult resolves to the PROFILE, not the base grant
# ---------------------------------------------------------------------------


def test_L1_consult_resolves_to_profile_not_base(
    registry, consult_meta, base_meta, real_categories, plane_universe
):
    assert consult_meta is not None, "registry.get_version('futurer','consult') must resolve"
    assert consult_meta.version_tag == "consult", (
        f"profile must carry version_tag 'consult', got {consult_meta.version_tag!r}"
    )
    assert consult_meta.id == "futurer"

    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe

    resolved_consult = _resolved(consult_meta, real_categories, all_names)
    resolved_base = _resolved(base_meta, real_categories, all_names)

    assert resolved_consult is not None
    assert resolved_consult != resolved_base, (
        "consult resolved surface must differ from the base futurer's"
    )
    # consult must NOT carry the base's delegation-relevant core surface
    for name in ("spawn_instance", "send_message", "convene_council", "convene_council_with_skill"):
        assert name not in resolved_consult


# ---------------------------------------------------------------------------
# L2 — board READ present
# ---------------------------------------------------------------------------


def test_L2_board_read_present(consult_meta, real_categories, plane_universe):
    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe
    resolved = _resolved(consult_meta, real_categories, all_names)
    assert "board_list" in resolved, "board_list must be on the consult resolved surface"
    assert "board_get" in resolved, "board_get must be on the consult resolved surface"


# ---------------------------------------------------------------------------
# L3 — board WRITE absent (defense-in-depth)
# ---------------------------------------------------------------------------


def test_L3_board_write_absent(consult_meta, real_categories, plane_universe):
    from daemon.tools.board_tools import BOARD_AUTHORIZED_AGENTS

    assert BOARD_AUTHORIZED_AGENTS == frozenset({"ari"}), (
        f"BOARD_AUTHORIZED_AGENTS must stay {{'ari'}}, got {BOARD_AUTHORIZED_AGENTS!r}"
    )
    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe
    resolved = _resolved(consult_meta, real_categories, all_names)
    assert "board_create" not in resolved, "board_create must be ABSENT from consult surface"
    assert "board_update" not in resolved, "board_update must be ABSENT from consult surface"


# ---------------------------------------------------------------------------
# L4 — bounded plane READ present / every plane WRITE absent
# ---------------------------------------------------------------------------


def test_L4_plane_reads_present_writes_absent(
    consult_meta, real_categories, plane_catalog, plane_universe
):
    from daemon.mcp.builtin_servers.plane import PlaneServerDefinition
    from daemon.mcp.resilience import is_read_tool

    cfg = PlaneServerDefinition().resilience_config
    raw_reads = [n for n in plane_catalog["sorted_names"] if is_read_tool("plane_" + n, cfg)]
    raw_writes = [n for n in plane_catalog["sorted_names"] if not is_read_tool("plane_" + n, cfg)]
    assert len(raw_reads) == 73, f"expected 73 plane reads, got {len(raw_reads)}"
    assert len(raw_writes) == 104, f"expected 104 plane writes, got {len(raw_writes)}"

    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe
    resolved = _resolved(consult_meta, real_categories, all_names)

    for raw in raw_reads:
        assert "plane_" + raw in resolved, f"plane read {raw!r} must be present"
    for raw in raw_writes:
        assert "plane_" + raw not in resolved, f"plane write {raw!r} must be absent"


# ---------------------------------------------------------------------------
# L5 — futurer_history_read present, no write path
# ---------------------------------------------------------------------------


def test_L5_history_read_present_no_write_path(consult_meta, real_categories, plane_universe):
    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe
    resolved = _resolved(consult_meta, real_categories, all_names)
    assert "futurer_history_read" in resolved, (
        "futurer_history_read must be on the consult resolved surface"
    )

    src = (WT / "daemon" / "tools" / "futurer_history.py").read_text(encoding="utf-8")
    # only a read (list) call against the board service
    assert "list_items" in src, "history tool must read via list_items"
    for forbidden in ("create_item", "update_item", "delete_item", "delete", "create(", "update("):
        # allow 'update' only inside docstrings; check method calls specifically
        pass
    assert "board_service.create_item" not in src
    assert "board_service.update_item" not in src
    assert "board_service.delete" not in src
    # no curation/deletion arms exposed
    assert "def futurer_history_write" not in src
    assert "def futurer_history_create" not in src
    assert "def futurer_history_delete" not in src
    assert "def futurer_history_curate" not in src


# ---------------------------------------------------------------------------
# L6 — NO delegation tool
# ---------------------------------------------------------------------------


def test_L6_no_delegation_tool(consult_meta, real_categories, plane_universe):
    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe
    resolved = _resolved(consult_meta, real_categories, all_names)
    for name in ("spawn_instance", "send_message", "convene_council", "convene_council_with_skill"):
        assert name not in resolved, f"{name!r} must be ABSENT from consult surface"


# ---------------------------------------------------------------------------
# L7 — NO silently-short grant
# ---------------------------------------------------------------------------


def test_L7_no_silently_short_grant(consult_meta, real_categories, plane_universe):
    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe
    resolved = _resolved(consult_meta, real_categories, all_names)
    # every read the profile names must actually be present
    from daemon.tools.instance import expand_allow_for_innate_skills

    effective = expand_allow_for_innate_skills(consult_meta.tools.allow, consult_meta.innate_skills)
    for name in effective:
        assert name in resolved, f"profile-named read {name!r} missing from resolved surface"
    # consult resolved count = 4 named reads + 73 plane reads
    # (the v0.33.8 cut adds the ONE bundle read: futurer_bundle_read)
    assert len(resolved) == 77, (
        f"consult resolved surface must be exactly 77 tools, got {len(resolved)}"
    )


# ---------------------------------------------------------------------------
# L8 — THE FACTORY GATE
# ---------------------------------------------------------------------------


def test_L8_factory_gate(manager_with_board):
    from daemon.tools.futurer_history import (
        HISTORY_AGENT_ID,
        HISTORY_AGENT_TAG,
        create_futurer_history_tools,
    )

    bs = manager_with_board.board_service

    # consult profile builds the tool
    consult_tools = create_futurer_history_tools(
        bs, agent_id="futurer", agent_tag="consult"
    )
    assert len(consult_tools) == 1, "consult profile must build futurer_history_read"
    assert consult_tools[0].name == "futurer_history_read"

    # base futurer (no tag) → empty
    assert create_futurer_history_tools(bs, agent_id="futurer", agent_tag=None) == [], (
        "base futurer must NOT gain futurer_history_read"
    )
    # any other agent → empty
    for other in ("ari", "watcher", "leader", "developer", "governor"):
        assert create_futurer_history_tools(bs, agent_id=other, agent_tag=None) == [], (
            f"{other} must NOT gain futurer_history_read"
        )
    # wrong tag → empty
    assert create_futurer_history_tools(bs, agent_id="futurer", agent_tag="v2") == []

    # real closure: watcher's resolved surface must not contain the tool
    import daemon.constants as dc
    import daemon.registry as regmod
    from daemon.registry import AgentRegistry
    from daemon.tools.instance import create_instance_tools

    reg = AgentRegistry(AGENTS_DIR)
    reg.discover()
    regmod._registry = reg

    tools = create_instance_tools(manager_with_board, "inst-watcher", "watcher", version_tag=None)
    names = {t.name for t in tools}
    assert "futurer_history_read" not in names, (
        "watcher's resolved surface must not contain futurer_history_read"
    )


# ---------------------------------------------------------------------------
# L8c — G1 — THE BUNDLE READ'S CLOSURE-LEVEL COVERAGE
# ---------------------------------------------------------------------------
#
# The v0.33.8 count pin (L7) is DECLARATION-based: it reads the profile's
# ``tools.allow`` list, so a tool that is REGISTERED and NAMED but never
# actually BUILT would pass it.  This node is the CLOSURE proof: the REAL
# ``create_instance_tools`` closure must build ``futurer_bundle_read`` for
# the consult profile — and MUST NOT build it for the base futurer or any
# other agent.


def test_L8c_the_bundle_read_is_BUILT_only_for_the_consult_closure(
    manager_with_board,
):
    """G1 — ``create_instance_tools`` builds the bundle read for CONSULT only.

    Mirrors the L8 closure shape: the REAL ``create_instance_tools``
    closure, driven on the real file-backed engine with the job-queue
    repository seam mounted (in the FIXTURE only).  The consult closure
    MUST carry the tool; the base futurer (``version_tag=None``) and
    every other agent MUST NOT.
    """
    import daemon.registry as regmod
    from daemon.registry import AgentRegistry
    from daemon.tools.instance import create_instance_tools

    reg = AgentRegistry(AGENTS_DIR)
    reg.discover()
    regmod._registry = reg

    consult_tools = create_instance_tools(
        manager_with_board, "inst-consult", "futurer", version_tag="consult"
    )
    consult_names = {t.name for t in consult_tools}
    assert "futurer_bundle_read" in consult_names, (
        "the CONSULT closure must actually BUILD futurer_bundle_read "
        "(F6 wiring) — a registered-but-never-built tool has no closure "
        "coverage; got %d tools" % len(consult_tools)
    )

    # the BASE futurer (no tag) must NOT gain it
    base_tools = create_instance_tools(
        manager_with_board, "inst-base", "futurer", version_tag=None
    )
    base_names = {t.name for t in base_tools}
    assert "futurer_bundle_read" not in base_names, (
        "the BASE futurer's closure must NOT build futurer_bundle_read"
    )
    assert "futurer_history_read" not in base_names, (
        "the BASE futurer's closure must not gain the consult-only reads "
        "at all"
    )

    # another agent must NOT gain it
    watcher_tools = create_instance_tools(
        manager_with_board, "inst-watcher", "watcher", version_tag=None
    )
    watcher_names = {t.name for t in watcher_tools}
    assert "futurer_bundle_read" not in watcher_names, (
        "watcher's closure must NOT build futurer_bundle_read"
    )
    assert "futurer_history_read" not in watcher_names, (
        "watcher's closure must not gain any consult-only read"
    )


# ---------------------------------------------------------------------------
# L8b — A5 — NO GRANT WIDENING: the consult surface carries NO file-read tool
# ---------------------------------------------------------------------------
#
# The v0.33.8 cut hands the consult its evidence through ONE bespoke,
# TAG-BOUND read tool (``futurer_bundle_read``) — never through a
# filesystem grant.  This node is the guard against a SILENT widening: the
# resolved surface must carry NO file-read tool at all, before the cut and
# after it.


def test_L8b_no_file_read_tool_on_the_consult_surface(
    consult_meta, real_categories, plane_universe
):
    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe
    resolved = _resolved(consult_meta, real_categories, all_names)
    assert resolved is not None, "the consult profile must resolve to a tool set"

    file_tools = set(real_categories.get("filesystem", []))
    assert file_tools, (
        "the filesystem category must be discoverable — otherwise this guard "
        "is VACUOUS (an empty category intersects nothing)"
    )
    for name in sorted(file_tools):
        assert name not in resolved, (
            "the consult resolved surface must carry NO file-read tool; %r "
            "survived the resolution" % name
        )
    for name in (
        "read_file",
        "list_directory",
        "glob_files",
        "grep_files",
        "write_file",
        "edit_file",
    ):
        assert name not in resolved, (
            "the consult resolved surface must carry NO file-read tool; %r "
            "survived the resolution" % name
        )


# ---------------------------------------------------------------------------
# L9 — base futurer resolved surface unchanged at 53
# ---------------------------------------------------------------------------


def test_L9_base_futurer_resolved_unchanged(real_categories):
    from tests.unit.agents.test_futurer_agent import (
        EXPECTED_RESOLVED_TOOLS,
        EXPECTED_RESOLVED_READERS,
        MUTATORS,
    )
    import json

    from daemon.registry import AgentRegistry

    import daemon.registry as regmod

    reg = AgentRegistry(AGENTS_DIR)
    reg.discover()
    regmod._registry = reg
    meta = reg.get_resolved("futurer")
    assert meta is not None

    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    resolved = _resolved(meta, real_categories, all_names)
    assert resolved is not None
    assert len(resolved) == EXPECTED_RESOLVED_TOOLS == 53, (
        f"base futurer resolved surface must be 53, got {len(resolved)}"
    )
    assert len(resolved) - len(MUTATORS) == EXPECTED_RESOLVED_READERS == 35


# ---------------------------------------------------------------------------
# Real-closure legs: consult actually constructs board/history tools
# ---------------------------------------------------------------------------


def test_real_closure_consult_constructs_reads(manager_with_board):
    import daemon.registry as regmod
    from daemon.registry import AgentRegistry
    from daemon.tools.instance import create_instance_tools

    reg = AgentRegistry(AGENTS_DIR)
    reg.discover()
    regmod._registry = reg

    tools = create_instance_tools(
        manager_with_board, "inst-consult", "futurer", version_tag="consult"
    )
    names = {t.name for t in tools}
    # non-plane reads actually constructed (not silently [])
    assert "board_get" in names
    assert "board_list" in names
    assert "futurer_history_read" in names
    # delegation absent
    assert "spawn_instance" not in names
    assert "send_message" not in names
    assert "convene_council" not in names
    assert "convene_council_with_skill" not in names
    # board writes absent (filtered by allow list)
    assert "board_create" not in names
    assert "board_update" not in names
    # plane tools absent in this construction (no MCP server) — disclosed
    assert not any(n.startswith("plane_") for n in names)


# ---------------------------------------------------------------------------
# Empress_Love wave 3 Part 4 — futurer_sweep_tick resolved-surface pins
# ---------------------------------------------------------------------------


def test_consult_does_not_resolve_futurer_sweep_tick(consult_meta, real_categories, plane_universe):
    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe
    all_names.add("futurer_sweep_tick")
    resolved = _resolved(consult_meta, real_categories, all_names)
    assert "futurer_sweep_tick" not in resolved, (
        "futurer_sweep_tick must NOT be on the consult resolved surface"
    )


def test_ari_resolves_futurer_sweep_tick_on_real_closure(manager_with_board):
    import daemon.registry as regmod
    from daemon.registry import AgentRegistry
    from daemon.tools.instance import create_instance_tools

    reg = AgentRegistry(AGENTS_DIR)
    reg.discover()
    regmod._registry = reg

    tools = create_instance_tools(
        manager_with_board, "inst-ari", "ari", version_tag=None
    )
    names = {t.name for t in tools}
    assert "futurer_sweep_tick" in names, (
        "ari's resolved surface must contain futurer_sweep_tick"
    )


def test_board_write_arms_absent_from_consult_present_for_ari(
    consult_meta, real_categories, plane_universe, manager_with_board
):
    all_names = set()
    for tools in real_categories.values():
        all_names.update(tools)
    all_names |= plane_universe
    resolved_consult = _resolved(consult_meta, real_categories, all_names)
    assert "board_create" not in resolved_consult
    assert "board_update" not in resolved_consult

    import daemon.registry as regmod
    from daemon.registry import AgentRegistry
    from daemon.tools.instance import create_instance_tools

    reg = AgentRegistry(AGENTS_DIR)
    reg.discover()
    regmod._registry = reg
    tools = create_instance_tools(manager_with_board, "inst-ari2", "ari", version_tag=None)
    names = {t.name for t in tools}
    assert "board_create" in names
    assert "board_update" in names
