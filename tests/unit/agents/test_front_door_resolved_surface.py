"""Part 0 — ORDERING PROOF: the front door's job/mission families resolve on
the RESOLVED (BUILT) surface. Green at the tip BEFORE any Empress_Lovely_Care edit.

Plan of record: ``.agents/shared/planning/empress-love/plan.md`` §4 Part 0,
§5 row 0, §8 step 1. The same module runs again after the full landing; the
gate is "unchanged", never "hoped".

Obligation (C5-cond-4): the auto-wake instance that comes up AFTER a promote
(``_arm_pending_wake_for_op``, ``daemon/tools/upgrade_tools.py``) must still
resolve the job family on the resolved surface. The wake lane targets the
literal agent id ``"ari"`` (``daemon/services/upgrade_journal_sweep.py`` —
``get_by_agent_id("ari")``), so the proof drives the REAL
``create_instance_tools`` closure for ``agent_id="ari"``.

Mechanism (b) — the template is the dead lane's S7 test
(``tests/unit/services/futurer_sweep/test_resolved_surface.py`` on
``feature/futurer-overnight-sweep``): a REAL file-backed SQLite engine under
the pytest scratch root, a REAL ``AgentRegistry(AGENTS_DIR).discover()``
installed as the process registry the closure reads, and the REAL closure
over a manager whose seams mirror the S7 construction. Every assertion is on
the BUILT tool objects' ``.name`` — never on ``agents/ari/meta.json``.

Why ``None`` job/mission services are legitimate here: the job and mission
families build UNCONDITIONALLY with LATE-BOUND services (jobtool-loss lane,
2026-12-23 — ``create_job_tools_if_available`` / ``create_mission_tools_if_available``),
so an unwired manager is exactly the boot-window / post-promote-wake shape this
proof protects. The name set must not shrink.

Negative controls (mutation-meaningful):
  * a job-less / mission-less profile resolves NONE of the family names;
  * dropping the ``job`` / ``mission`` CATEGORY MAPPINGS from the category map
    — while the declaration still says ``"job"`` — strips the family from the
    resolved set (except names the declaration spells out literally). So this
    proof goes RED if the registry ever loses the mapping, not only if the
    meta.json changes.

Never a declaration grep. No daemon boot, no live daemon contact, no network.
"""
import sys

sys.dont_write_bytecode = True

import pathlib
from unittest.mock import AsyncMock, MagicMock

import pytest

# ---------------------------------------------------------------------------
# Path constants — resolved against THIS file's own location (never a
# hard-coded host path): tests/unit/agents/<this>.py -> parents[3] == repo root.
# ---------------------------------------------------------------------------
WT = pathlib.Path(__file__).resolve().parents[3]
AGENTS_DIR = WT / "agents"

#: The job family the front door must resolve on the BUILT surface.
JOB_FAMILY = frozenset(
    {
        "job_create",
        "job_cancel",
        "job_retry",
        "job_delete",
        "job_restore",
        "job_continue",
        "job_inject",
        "job_answer",
        "job_pause",
        "job_resume",
        "queue_create",
        "queue_update",
        "dlq_replay",
    }
)
#: The mission family (read-only read-model projection).
MISSION_FAMILY = frozenset({"get_mission", "await_mission", "list_missions"})
FAMILIES = JOB_FAMILY | MISSION_FAMILY

#: Declared DENY — owned by the ``job`` category, so the deny must win over
#: the category grant on the built surface.
ABSENT = frozenset({"watch_job", "watch_jobs"})

#: The front door and the wake lane's target are the same agent id.
FRONT_DOOR_AGENT = "ari"
WAKE_LANE_AGENT = "ari"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _empress_lovely_care_never_set(monkeypatch):
    """The lane's flag is never read by this proof; an ambient value must not
    color it (fence: never set ``Empress_Lovely_Care`` in a real env — tests only)."""
    monkeypatch.delenv("Empress_Lovely_Care", raising=False)
    yield


@pytest.fixture(scope="module")
def registry():
    """The REAL registry over the worktree's ``agents/`` dir, installed as the
    process registry ``_apply_tool_filter`` reads via ``get_registry()``.
    Saved and restored so the module leaves no global behind."""
    import daemon.registry as regmod
    from daemon.registry import AgentRegistry

    r = AgentRegistry(AGENTS_DIR)
    r.discover()
    prev = regmod._registry
    regmod._registry = r
    try:
        yield r
    finally:
        regmod._registry = prev


@pytest.fixture(scope="module")
def real_categories():
    """The REAL category -> tool-name map (runtime ownership map, AST scan +
    live registry merged) — the same source ``test_futurer_agent.py`` uses."""
    from tests.unit.agents.test_futurer_agent import _real_tool_categories

    return _real_tool_categories()


@pytest.fixture(scope="module")
def manager(tmp_path_factory):
    """Manager seams mirroring the dead lane's S7 construction: a REAL
    file-backed SQLite engine (under the pytest scratch root — never inside
    the worktree), the system project seeded, a REAL ``BoardService``, and a
    MagicMock manager whose job/mission/instance/project services are
    deliberately ``None`` (late-bound — see the module docstring)."""
    import daemon.constants as dc
    from daemon.models.board import BoardItem  # noqa: F401 - register table
    from daemon.repositories.project.repository import SQLModelProjectRepository
    from daemon.services.board_service import BoardService
    from sqlmodel import SQLModel
    from tests.helpers.room_harness import make_room_engine

    tmp = tmp_path_factory.mktemp("front_door")
    eng = make_room_engine(tmp, "front_door.db")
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
    mgr.ensure_mcp_preloaded = AsyncMock()
    mgr.config.limits.max_children_per_instance = 0
    mgr.config.llm.allowed_models = ["vision"]
    ls = MagicMock()
    ls._format_model_fallback_notice = lambda *a, **k: ""
    mgr._lifecycle_service = ls
    try:
        yield mgr
    finally:
        eng.dispose()


@pytest.fixture(scope="module")
def ari_meta(registry):
    meta = registry.get_resolved(FRONT_DOOR_AGENT)
    assert meta is not None, "registry.get_resolved('ari') must resolve"
    return meta


@pytest.fixture(scope="module")
def built_ari_names(manager):
    """The BUILT surface: the REAL closure for agent_id='ari' (no version tag)."""
    from daemon.tools.instance import create_instance_tools

    tools = create_instance_tools(manager, "inst-ari", FRONT_DOOR_AGENT, version_tag=None)
    return {t.name for t in tools}


def _resolved(meta, categories, all_tool_names=None):
    """The membership test ``_apply_tool_filter`` applies on the BUILT list."""
    from daemon.tools.instance import expand_allow_for_innate_skills, resolve_tool_filter

    effective = expand_allow_for_innate_skills(meta.tools.allow, meta.innate_skills)
    return resolve_tool_filter(
        allow=effective,
        deny=meta.tools.deny,
        tool_categories={k: list(v) for k, v in categories.items()},
        all_tool_names=set(all_tool_names or ()),
    )


# ---------------------------------------------------------------------------
# L1 — THE BUILT SURFACE: job + mission families present, watch_* absent
# ---------------------------------------------------------------------------


def test_L1_built_ari_surface_carries_job_and_mission_families(built_ari_names):
    missing = sorted(FAMILIES - built_ari_names)
    assert missing == [], (
        "the BUILT ari surface lost front-door tools (jobtool-loss regression "
        f"— the post-promote wake could not enqueue/cancel/track): {missing}"
    )
    # the declaration's deny must win over the ``job`` category grant
    leaked = sorted(ABSENT & built_ari_names)
    assert leaked == [], f"denied watch tools leaked onto the built surface: {leaked}"


def test_L1b_built_surface_is_not_vacuous(built_ari_names):
    """Guard: the closure actually built a surface (an empty list would make
    the ABSENT assertion in L1 vacuous)."""
    assert len(built_ari_names) >= len(FAMILIES), (
        f"closure built only {len(built_ari_names)} tools — suspiciously small"
    )


# ---------------------------------------------------------------------------
# L2 — the resolved membership set agrees with the BUILT surface
# ---------------------------------------------------------------------------


def test_L2_resolved_set_carries_families_and_drops_watch(ari_meta, real_categories):
    resolved = _resolved(ari_meta, real_categories)
    assert resolved is not None
    assert FAMILIES <= resolved, (
        f"resolved membership set is missing family members: {sorted(FAMILIES - resolved)}"
    )
    assert not (resolved & ABSENT), "deny must remove watch_job/watch_jobs from the resolved set"


# ---------------------------------------------------------------------------
# L3 — NEGATIVE CONTROL: a job-less / mission-less profile resolves NONE
# ---------------------------------------------------------------------------


def test_L3_negative_control_jobless_profile_resolves_none(ari_meta, real_categories):
    from daemon.tools.instance import expand_allow_for_innate_skills

    effective = expand_allow_for_innate_skills(ari_meta.tools.allow, ari_meta.innate_skills)
    # strip the categories AND every literal family member the declaration spells out
    jobless = [e for e in effective if e not in {"job", "mission"} and e not in FAMILIES]
    assert jobless != effective, "control profile must differ from ari's"

    from daemon.tools.instance import resolve_tool_filter

    resolved = resolve_tool_filter(
        allow=jobless,
        deny=ari_meta.tools.deny,
        tool_categories={k: list(v) for k, v in real_categories.items()},
        all_tool_names=set(),
    )
    assert resolved is not None
    hit = sorted(resolved & FAMILIES)
    assert hit == [], (
        "without the job/mission categories the family must NOT resolve — the "
        f"categories are what carry it (resolved anyway: {hit})"
    )


# ---------------------------------------------------------------------------
# L4 — MUTATION PIN: drop the CATEGORY MAPPING while the declaration says "job"
# ---------------------------------------------------------------------------


def test_L4_mutation_pin_category_mapping_is_load_bearing(ari_meta, real_categories):
    """If the registry loses the ``job``/``mission`` mappings, the resolved set
    must LOSE the family even though meta.json still says ``"job"`` — so L1/L2
    cannot be satisfied by the declaration alone."""
    from daemon.tools.instance import expand_allow_for_innate_skills

    effective = set(expand_allow_for_innate_skills(ari_meta.tools.allow, ari_meta.innate_skills))
    assert "job" in effective and "mission" in effective, "ari's declaration must name both categories"

    dropped = {k: list(v) for k, v in real_categories.items() if k not in {"job", "mission"}}
    assert "job" not in dropped and "mission" not in dropped

    resolved = _resolved(ari_meta, dropped)
    assert resolved is not None
    literal_family = FAMILIES & effective  # e.g. 'job_inject' is spelled out literally
    survivors = sorted((resolved & FAMILIES) - literal_family)
    assert survivors == [], (
        "dropping the job/mission category mappings did NOT strip the family — "
        f"the mapping is not what carries it (survivors: {survivors})"
    )
    # the control is two-sided: with the REAL map the family is fully present
    full = _resolved(ari_meta, real_categories)
    assert FAMILIES <= full


# ---------------------------------------------------------------------------
# L5 — WAKE LEG (C5-cond-4): the wake lane's agent resolves through the SAME
# registry the closure reads
# ---------------------------------------------------------------------------


def test_L5_wake_agent_resolves_through_the_closure_registry(registry, built_ari_names):
    import daemon.registry as regmod
    from daemon.registry import get_registry

    # the closure reads exactly this registry object
    assert regmod._registry is registry
    assert get_registry() is registry
    # the wake lane's target id resolves on it
    meta = registry.get_resolved(WAKE_LANE_AGENT)
    assert meta is not None, f"registry.get_resolved({WAKE_LANE_AGENT!r}) must resolve"
    assert meta.id == FRONT_DOOR_AGENT
    # and the closure for that id builds the families (the post-promote wake shape)
    assert FAMILIES <= built_ari_names


def test_L5b_wake_lane_targets_the_literal_ari_id():
    """Pin the wake lane's literal target so a change there re-runs this proof."""
    src = (WT / "daemon" / "services" / "upgrade_journal_sweep.py").read_text(encoding="utf-8")
    assert 'get_by_agent_id("ari")' in src, (
        "the pending-wake lane no longer targets the literal agent id 'ari' — "
        "re-derive Part 0 (plan §4 Part 0 / C5-cond-4)"
    )
