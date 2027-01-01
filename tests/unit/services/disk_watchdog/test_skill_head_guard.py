"""Hermetic harness for the skill-head guard (M1, URGENT#6 disk).

No DB, no network. Uses REAL predicates (is_servable_skill,
resolve_head_for_name, parse_frontmatter_version) and in-memory fake repos.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from daemon.repositories.skill.repository import is_servable_skill
from daemon.services import skill_lineage_head as hl
from daemon.services.disk_watchdog import skill_head_guard as shg
from daemon.services.disk_watchdog.skill_head_guard import (
    KIND_LANE_SKILL,
    OK,
    SKILL_HEAD_UNKNOWN,
    SKILL_HEAD_UNRESOLVABLE,
    STALE_SKILL_HEAD,
    SkillHeadVerdict,
    check_skill_head,
)

PROJECT_ID = "83da04de-a410-4fb5-9e92-251a99d28a52"
HEAD_ID = "2f735f66-efa5-48bb-8205-dab404a4ecfd"
GEN0_ID = "ccc2e378-56a4-4725-986f-2a895b651b38"
SIBLING_ID = "7f4dddbb-0000-0000-0000-000000000000"
TEMPLATE_ID = "5fbdff22-93d5-44ea-bf3f-19e269cbd320"

V1_2 = "---\nversion: 1.2.0\n---\n# gen0 body\n"
V1_3 = "---\nversion: 1.3.0\n---\n# template body\n"
V1_12 = "---\nversion: 1.12.0\n---\n# head body\n"


def _gen0(*, active=True, lineage="bank_clone", content=V1_2):
    return SimpleNamespace(
        id=GEN0_ID,
        name="lane-disk-sweep",
        content=content,
        project_id=PROJECT_ID,
        generation=0,
        is_active=active,
        status="active" if active else "inactive",
        lineage_origin=lineage,
        created_at="2026-01-01T00:00:00",
    )


def _sibling(*, active=False):
    return SimpleNamespace(
        id=SIBLING_ID,
        name="lane-disk-sweep",
        content="---\nversion: 1.1.0\n---\n# sibling\n",
        project_id=PROJECT_ID,
        generation=1,
        is_active=active,
        status="active" if active else "inactive",
        lineage_origin="evolved",
        created_at="2026-01-02T00:00:00",
    )


def _head(content=V1_12):
    return SimpleNamespace(
        id=HEAD_ID,
        name="lane-disk-sweep",
        content=content,
        project_id="71931ae0-0000-0000-0000-000000000000",
        generation=10,
        is_active=True,
        status="active",
        created_at="2026-02-01T00:00:00",
    )


def _template(content=V1_3):
    return SimpleNamespace(
        id=TEMPLATE_ID,
        name="lane-disk-sweep",
        content=content,
        created_at="2026-01-01T00:00:00",
        template_version=hl.parse_frontmatter_version(content) or "1.3.0",
        agent_id="maintenancer",
    )


class SpyRepo:
    """Records every call; exposes only read-ish getters."""

    def __init__(self, *, gen0=None, siblings=(), head=None, template=None):
        self._gen0 = gen0
        self._siblings = list(siblings)
        self._head = head
        self._template = template
        self.calls: list[tuple] = []

    def get_by_name(self, project_id=None, name=None, generation=0, **kw):
        self.calls.append(("get_by_name", project_id, name, generation))
        if generation == 0:
            return self._gen0
        return None

    def list_by_name(self, project_id, name):
        self.calls.append(("list_by_name", project_id, name))
        rows = []
        if self._gen0 is not None:
            rows.append(self._gen0)
        rows.extend(self._siblings)
        # freshest first: sort by generation desc
        rows = sorted(rows, key=lambda r: getattr(r, "generation", 0), reverse=True)
        return rows

    def list_by_name_all_scopes(self, name):
        self.calls.append(("list_by_name_all_scopes", name))
        rows = []
        if self._head is not None:
            rows.append(self._head)
        if self._gen0 is not None:
            rows.append(self._gen0)
        for s in self._siblings:
            rows.append(s)
        return rows


class SpyBank:
    def __init__(self, template=None):
        self._template = template
        self.calls: list[tuple] = []

    def get_by_name_and_agent(self, name, agent_id):
        self.calls.append(("get_by_name_and_agent", name, agent_id))
        return self._template

    def get_by_name_any_agent(self, name):
        self.calls.append(("get_by_name_any_agent", name))
        return self._template


class RaisingListerRepo:
    """get_by_name + list_by_name work; list_by_name_all_scopes raises."""

    def __init__(self, *, gen0=None):
        self._gen0 = gen0 if gen0 is not None else _gen0(active=True, lineage="bank_clone", content=V1_2)
        self.calls: list[tuple] = []

    def get_by_name(self, project_id=None, name=None, generation=0, **kw):
        self.calls.append(("get_by_name", project_id, name, generation))
        if generation == 0:
            return self._gen0
        return None

    def list_by_name(self, project_id, name):
        self.calls.append(("list_by_name", project_id, name))
        rows = []
        if self._gen0 is not None:
            rows.append(self._gen0)
        return rows

    def list_by_name_all_scopes(self, name):
        self.calls.append(("list_by_name_all_scopes", name))
        raise RuntimeError("boom")


class NoListerRepo:
    """Attribute list_by_name_all_scopes absent entirely."""

    def __init__(self, *, gen0=None):
        self._gen0 = gen0 if gen0 is not None else _gen0(active=True, lineage="bank_clone", content=V1_2)
        self.calls: list[tuple] = []

    def get_by_name(self, project_id=None, name=None, generation=0, **kw):
        if generation == 0:
            return self._gen0
        return None

    def list_by_name(self, project_id, name):
        rows = []
        if self._gen0 is not None:
            rows.append(self._gen0)
        return rows


class EmptyScopesRepo:
    """list_by_name_all_scopes returns [] (genuine zero candidates)."""

    def __init__(self, *, gen0=None):
        self._gen0 = gen0
        self.calls: list[tuple] = []

    def get_by_name(self, project_id=None, name=None, generation=0, **kw):
        if generation == 0:
            return self._gen0
        return None

    def list_by_name(self, project_id, name):
        rows = []
        if self._gen0 is not None:
            rows.append(self._gen0)
        return rows

    def list_by_name_all_scopes(self, name):
        self.calls.append(("list_by_name_all_scopes", name))
        return []


def _run(gen0, siblings, head, template, template_content=None):
    if template_content is not None:
        template = _template(content=template_content)
    sr = SpyRepo(gen0=gen0, siblings=siblings, head=head, template=template)
    sb = SpyBank(template=template)
    v = check_skill_head(
        "disk-cleanup",
        project_id=PROJECT_ID,
        skill_repo=sr,
        skill_bank_repo=sb,
        agent_id="maintenancer",
    )
    return v, sr, sb


# ---------------- scenarios ----------------


def test_before():
    v, sr, sb = _run(
        gen0=_gen0(active=True),
        siblings=[_sibling(active=False)],
        head=_head(),
        template=_template(content=V1_3),
    )
    assert v.verdict == STALE_SKILL_HEAD
    assert v.loadable_version == "1.3.0"
    assert v.loadable_source == "template"
    assert v.head_version == "1.12.0"


def test_main():
    v, sr, sb = _run(
        gen0=_gen0(active=True),
        siblings=[_sibling(active=False)],
        head=_head(content=V1_12),
        template=_template(content=V1_12),
        template_content=V1_12,
    )
    assert v.verdict == OK
    assert v.loadable_version == "1.12.0"
    assert v.loadable_source == "template"
    # byte-identical version to head
    assert v.loadable_version == v.head_version


def test_alt1():
    v, sr, sb = _run(
        gen0=_gen0(active=False),
        siblings=[_sibling(active=False)],
        head=_head(),
        template=_template(content=V1_3),
    )
    assert v.verdict == SKILL_HEAD_UNRESOLVABLE


def test_alt2():
    v, sr, sb = _run(
        gen0=_gen0(active=False),
        siblings=[_sibling(active=False)],
        head=_head(),
        template=_template(content=V1_12),
        template_content=V1_12,
    )
    assert v.verdict == SKILL_HEAD_UNRESOLVABLE


# ---------------- pins ----------------


def test_read_only_spy():
    # ensure no write-like calls across all scenarios
    for active in (True, False):
        for tcontent in (V1_3, V1_12):
            v, sr, sb = _run(
                gen0=_gen0(active=active),
                siblings=[_sibling(active=False)],
                head=_head(),
                template=_template(content=tcontent),
                template_content=tcontent,
            )
            all_calls = [c[0] for c in sr.calls + sb.calls]
            for c in all_calls:
                assert not any(
                    w in c.lower() for w in ("update", "delete", "insert", "clone", "refresh", "add")
                ), c


def test_kind_lane_skill_pin():
    assert KIND_LANE_SKILL == {"disk-cleanup": "lane-disk-sweep"}
    assert KIND_LANE_SKILL["disk-cleanup"] == "lane-disk-sweep"


def test_unmapped_kind_is_ok():
    v = check_skill_head(
        "worktree-reclaim",
        project_id=PROJECT_ID,
        skill_repo=SpyRepo(gen0=_gen0()),
        skill_bank_repo=SpyBank(template=_template()),
    )
    assert v.verdict == OK


def test_unknown_on_read_failure():
    class BrokenRepo:
        def get_by_name(self, **kw):
            raise RuntimeError("boom")

        def list_by_name(self, *a, **k):
            raise RuntimeError("boom")

        def list_by_name_all_scopes(self, *a, **k):
            raise RuntimeError("boom")

    v = check_skill_head(
        "disk-cleanup",
        project_id=PROJECT_ID,
        skill_repo=BrokenRepo(),
        skill_bank_repo=SpyBank(template=_template()),
    )
    assert v.verdict == SKILL_HEAD_UNKNOWN


def test_repo_file_export_pin():
    import os

    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
        "agents",
        "maintenancer",
        "skills-template",
        "lane-disk-sweep.md",
    )
    # simpler: relative to cwd
    path = "agents/maintenancer/skills-template/lane-disk-sweep.md"
    text = open(path).read()
    assert hl.parse_frontmatter_version(text) == "1.13.0"
    assert text.count("<!-- BEGIN ADDED") >= 25


def test_actuator_hook_no_spend(monkeypatch):
    """Pin (ii): a STALE verdict refuses before token burn / anchor."""
    from daemon.services.disk_watchdog.actuation import Actuator, DispatchResult
    from daemon.services.disk_watchdog.config import WatchdogConfig
    from daemon.services.disk_watchdog.evaluator import Evaluator
    from daemon.services.disk_watchdog.fences import Fences

    # Build a minimal engine-less actuator via monkeypatching repos.
    import types

    class FakeEngine:
        pass

    cfg = WatchdogConfig(
        mount="/",
        cap_ratio=0.91,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        valid=True,
        invalid_reason="",
    )
    ev = Evaluator(cfg)

    # sustained verdict
    from tests.unit.services.disk_watchdog.conftest import make_sample

    verdict = ev.evaluate(
        [make_sample(used_ratio=0.99, offset_s=0.0), make_sample(used_ratio=0.99, offset_s=300.0)]
    )

    fences = Fences.__new__(Fences)
    # Use a real in-memory engine for fences
    from sqlmodel import SQLModel, create_engine
    from sqlalchemy.pool import StaticPool

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    # load tables
    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert,
        DiskWatchdogLaneAnchor,
        DiskWatchdogSample,
        DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.message_queue.models import MessageQueue  # noqa: F401
    from daemon.repositories.source.models import SourceConfig  # noqa: F401

    SQLModel.metadata.create_all(engine)
    fences = Fences(engine, cfg)

    act = Actuator(
        engine,
        cfg,
        evaluator=ev,
        fences=fences,
        job_queue_service_provider=lambda: None,
        agent_exists=lambda _a: True,
        skill_head_guard_required=False,
    )

    # Track token burns / anchors
    burns = {"n": 0}
    anchors = {"n": 0}

    orig_consume = getattr(ev, "consume_token", None)

    def spy_consume(*a, **k):
        burns["n"] += 1
        return orig_consume(*a, **k) if orig_consume else True

    ev.consume_token = spy_consume

    orig_record = fences.record_anchor

    def spy_record(*a, **k):
        anchors["n"] += 1
        return orig_record(*a, **k)

    fences.record_anchor = spy_record

    # Force the guard to return STALE via checker
    act.skill_head_checker = lambda kind: SkillHeadVerdict(
        verdict=STALE_SKILL_HEAD,
        skill_name="lane-disk-sweep",
        loadable_version="1.3.0",
        loadable_source="template",
        head_version="1.12.0",
        reason="stale",
    )

    import asyncio

    res = asyncio.run(act.dispatch_reclaim_lane(verdict))
    assert res.dispatched is False
    assert "STALE_SKILL_HEAD" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


def test_is_servable_importable():
    assert callable(is_servable_skill)


def test_parse_frontmatter_importable():
    assert hl.parse_frontmatter_version(V1_12) == "1.12.0"


def test_resolve_head_importable():
    # smoke
    sr = SpyRepo(gen0=_gen0(active=True), siblings=[_sibling(active=False)], head=_head())
    sb = SpyBank(template=_template())
    h = hl.resolve_head_for_name("lane-disk-sweep", skill_repo=sr, skill_bank_repo=sb)
    assert h is not None
    assert h.version == "1.12.0"


# ---------------- added pins (URGENT #6-REPAIR) ----------------


def test_raising_lister_repo_unknown_carries_loadable_version():
    gen0 = _gen0(active=True, lineage="bank_clone", content=V1_2)
    repo = RaisingListerRepo(gen0=gen0)
    bank = SpyBank(template=_template(content=V1_3))
    v = check_skill_head(
        "disk-cleanup",
        project_id=PROJECT_ID,
        skill_repo=repo,
        skill_bank_repo=bank,
        agent_id="maintenancer",
    )
    assert v.verdict == SKILL_HEAD_UNKNOWN
    assert v.loadable_version == "1.3.0"


def test_no_lister_repo_unknown():
    gen0 = _gen0(active=True, lineage="bank_clone", content=V1_2)
    repo = NoListerRepo(gen0=gen0)
    bank = SpyBank(template=_template(content=V1_3))
    v = check_skill_head(
        "disk-cleanup",
        project_id=PROJECT_ID,
        skill_repo=repo,
        skill_bank_repo=bank,
        agent_id="maintenancer",
    )
    assert v.verdict == SKILL_HEAD_UNKNOWN


def test_genuine_no_head_ok_carries_loadable_version():
    gen0 = _gen0(active=True, lineage="evolved", content=V1_2)
    repo = EmptyScopesRepo(gen0=gen0)
    bank = SpyBank(template=None)
    v = check_skill_head(
        "disk-cleanup",
        project_id=PROJECT_ID,
        skill_repo=repo,
        skill_bank_repo=bank,
        agent_id="maintenancer",
    )
    assert v.verdict == OK
    assert v.loadable_version == "1.2.0"


def test_zero_candidate_unparseable_body_is_stale():
    gen0 = _gen0(active=True, lineage="evolved", content="# no frontmatter\n")
    repo = EmptyScopesRepo(gen0=gen0)
    bank = SpyBank(template=None)
    v = check_skill_head(
        "disk-cleanup",
        project_id=PROJECT_ID,
        skill_repo=repo,
        skill_bank_repo=bank,
        agent_id="maintenancer",
    )
    assert v.verdict == STALE_SKILL_HEAD


def test_raising_lister_unparseable_body_unknown():
    gen0 = _gen0(active=True, lineage="evolved", content="# no frontmatter\n")
    repo = RaisingListerRepo(gen0=gen0)
    bank = SpyBank(template=None)
    v = check_skill_head(
        "disk-cleanup",
        project_id=PROJECT_ID,
        skill_repo=repo,
        skill_bank_repo=bank,
        agent_id="maintenancer",
    )
    assert v.verdict == SKILL_HEAD_UNKNOWN


def test_dispatch_seam_pin_raising_lister():
    import asyncio

    from tests.unit.services.disk_watchdog.test_guard_fail_closed import (
        _actuator,
        _engine,
        _track,
        _verdict,
    )

    engine = _engine()
    gen0 = _gen0(active=True, lineage="bank_clone", content=V1_2)
    repo = RaisingListerRepo(gen0=gen0)

    act, ev, fences = _actuator(
        engine,
        skill_repo_provider=lambda: repo,
        skill_bank_repo_provider=lambda: SpyBank(template=_template()),
        project_repo_provider=lambda: SimpleNamespace(
            get=lambda _p: SimpleNamespace(project_id=PROJECT_ID),
            get_by_name=lambda _n: SimpleNamespace(project_id=PROJECT_ID),
        ),
    )

    burns = {"n": 0}
    anchors = {"n": 0}

    orig_consume = getattr(ev, "consume_token", None)

    def spy_consume(*a, **k):
        burns["n"] += 1
        return orig_consume(*a, **k) if orig_consume else True

    ev.consume_token = spy_consume

    orig_record = fences.record_anchor

    def spy_record(*a, **k):
        anchors["n"] += 1
        return orig_record(*a, **k)

    fences.record_anchor = spy_record

    _track(engine, fences, ev)

    res = asyncio.run(act.dispatch_reclaim_lane(_verdict(ev)))
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


def test_default_import_branch_does_not_refuse_repo_build_failed(
    monkeypatch,
):
    """Exercise the DEFAULT import branch (no repo providers injected).

    The production Actuator is built without repo providers, so this is the
    production path. Before the fix the broken ``ProjectRepository`` import
    raised ImportError, was swallowed, and the guard refused with
    "skill-head repo build failed" on every dispatch.
    """
    from sqlmodel import SQLModel, create_engine
    from sqlalchemy.pool import StaticPool

    import daemon.repositories.skill.models  # noqa: F401
    import daemon.repositories.project.models  # noqa: F401
    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert,
        DiskWatchdogLaneAnchor,
        DiskWatchdogSample,
        DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.message_queue.models import MessageQueue  # noqa: F401
    from daemon.repositories.source.models import SourceConfig  # noqa: F401

    from daemon.repositories.project.repository import SQLModelProjectRepository
    from daemon.services.disk_watchdog.actuation import Actuator
    from daemon.services.disk_watchdog.evaluator import Evaluator
    from daemon.services.disk_watchdog.fences import Fences
    from daemon.services.disk_watchdog.skill_head_guard import SkillHeadVerdict
    from tests.unit.services.disk_watchdog.test_run_now import _cfg

    # Fail-closed pin: an ambient opt-out env var must not vacuate this
    # test (a True argument alone is NOT enough — actuation.py ANDs it
    # with the env, so the ambient value has to be neutralised too).
    monkeypatch.delenv("ENSEMBLE_SKILL_HEAD_GUARD_REQUIRED", raising=False)

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    SQLModelProjectRepository(engine).ensure_system_default_project()

    cfg = _cfg()
    ev = Evaluator(cfg)
    fences = Fences(engine, cfg)
    act = Actuator(
        engine,
        cfg,
        evaluator=ev,
        fences=fences,
        agent_exists=lambda _a: True,
        skill_head_guard_required=True,
    )
    assert act._skill_head_guard_required is True

    v = act._run_skill_head_guard("disk-cleanup")
    assert v is not None
    assert isinstance(v, SkillHeadVerdict)
    assert getattr(v, "reason", "") != "skill-head repo build failed"
