"""The SERVABLE predicate — a deactivated skill body is NEVER served.

S1 (skill-delivery-truth lane): the live corpus served DEACTIVATED
skill bodies. Rolling-24h census on ``skill_usage_records`` JOIN
``skills`` (live PG ``ensemble_prod``, 2026-12-02): the lane's SETTLED
pair is **40** usage rows on the narrow reading (``is_active=false``
AND ``status='inactive'``) and **42** on ``is_active=false`` alone,
across **5** distinct skills — every one of them from
``agent_id='worker'``, i.e. the ``<meta>`` explicit-skill path.

The window SLIDES: a re-measurement of the same query at
2026-12-02T13:20:06Z reads **33** on both narrow readings (the older
rows age out), and **49** on the brief's wider ``status<>'active'``
filter — the extra rows are the ``is_active=true,
status='ab_testing'`` A/B ARMS, which the SERVABLE predicate
deliberately keeps servable.

THE PREDICATE (one definition, shared by every serving path)::

    SERVABLE  ⇔  NOT(is_active is False)  AND  status ∈ {"active", "ab_testing"}

``daemon/repositories/skill/repository.py::is_servable_skill`` is that
definition. This pack pins:

* the predicate's truth table (including the duck-typed candidate
  that carries no ``is_active`` attribute — a file-backed project
  skill — which must NOT be treated as deactivated);
* (a) the auto-search path — a non-servable body is absent from the
  RENDERED injection text;
* (b)+(e) the explicit ``<meta>``-skill path — a non-servable row is
  refused, and a SERVABLE sibling of the same name is served instead;
* (c) the low-match advertiser — a name whose rows are all retired is
  not advertised;
* (d) the A/B arm stays servable (``is_active=True`` +
  ``status='ab_testing'``);
* the serve/render boundary — the fail-closed tripwire.

The DISCRIMINATING assertion is the ABSENCE of the deactivated body
from the rendered text: the deactivated skill's content carries a
unique marker, and the marker must not appear anywhere in the
injection block.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import pytest

from daemon.repositories.skill.repository import (
    SERVING_STATUSES,
    is_servable_skill,
)
from daemon.services import skill_injection_metrics as metrics
from daemon.services.skill_injection_service import SkillInjectionService

DEACTIVATED_MARKER = "DEACTIVATED-BODY-MARKER"
LIVE_MARKER = "LIVE-BODY-MARKER"


# ============================================================
# Fixtures / doubles
# ============================================================


@pytest.fixture(autouse=True)
def _reset_counters():
    """Zero the module-level counters around every test."""
    metrics.reset_deactivated_served_total()
    metrics.reset_deactivated_refused_total()
    yield
    metrics.reset_deactivated_served_total()
    metrics.reset_deactivated_refused_total()


def make_skill(
    *,
    skill_id: str = "skill-1",
    name: str = "test-pack-execution",
    content: str = "# Body",
    project_id: str | None = "proj-1",
    is_active: Any = True,
    status: Any = "active",
    ab_test_group: str | None = None,
) -> SimpleNamespace:
    """A stand-in for a :class:`Skill` row (real attribute semantics)."""
    return SimpleNamespace(
        id=skill_id,
        name=name,
        description="desc",
        content=content,
        project_id=project_id,
        is_active=is_active,
        status=status,
        ab_test_group=ab_test_group,
    )


class FakeSkillRepo:
    """Duck-typed ``SkillRepository`` double.

    ``rows_by_name`` holds EVERY row carrying a name (any generation,
    any status) — the shape ``SkillRepository.list_by_name`` returns.
    """

    def __init__(self, rows_by_name: dict[str, list[Any]] | None = None) -> None:
        self.rows_by_name = rows_by_name or {}
        self.variants: list[Any] = []

    def list_by_name(self, project_id, name):  # noqa: D102 — test double
        return list(self.rows_by_name.get(name, []))

    def get_by_name(self, project_id, name, generation=0):  # noqa: D102
        rows = self.rows_by_name.get(name, [])
        for row in rows:
            if getattr(row, "generation", 0) == generation:
                return row
        return None

    def get_active_variant(self, project_id, name):  # noqa: D102
        for row in self.rows_by_name.get(name, []):
            if getattr(row, "is_active", None) is True:
                return row
        return None

    def get_ab_variants(self, ab_test_group):  # noqa: D102
        return list(self.variants)


class FakeAbTestRepo:
    """Duck-typed ``SkillABTestRepository`` double (no open A/B test)."""

    def get_by_group(self, group):  # noqa: D102
        return None

    def increment_comparison(self, group):  # noqa: D102
        return None


class FakeSearchService:
    """Duck-typed ``SkillSearchService`` double."""

    def __init__(self, injected=None, low_match=None) -> None:
        self.injected = list(injected or [])
        self.low_match = list(low_match or [])

    async def search(self, *args, **kwargs):  # noqa: D102
        return {"injected": list(self.injected), "low_match": list(self.low_match)}


class FakeConfig:
    max_inject_skills = 2


def make_service(
    *,
    search_service: Any = None,
    skill_repo: Any = None,
) -> SkillInjectionService:
    """Build a :class:`SkillInjectionService` over the doubles above."""
    return SkillInjectionService(
        search_service=search_service if search_service is not None else FakeSearchService(),
        config=FakeConfig(),
        ab_test_repo=FakeAbTestRepo(),
        skill_repo=skill_repo if skill_repo is not None else FakeSkillRepo(),
    )


# ============================================================
# The predicate itself
# ============================================================


class TestThePredicate:
    """``is_servable_skill`` — the ONE explicit SERVABLE predicate."""

    def test_an_active_row_is_servable(self):
        assert is_servable_skill(make_skill()) is True

    def test_a_deactivated_row_is_not_servable(self):
        assert is_servable_skill(make_skill(is_active=False)) is False

    def test_a_zero_is_active_is_not_servable(self):
        # The PG column is a boolean but SQLite/legacy rows can carry 0.
        assert is_servable_skill(make_skill(is_active=0)) is False

    def test_a_non_serving_status_is_not_servable_even_when_active(self):
        # The E4.3 belt dropped ONLY ``is_active=False`` — a row with
        # ``is_active=True`` + ``status='inactive'`` used to be served.
        assert is_servable_skill(make_skill(status="inactive")) is False
        assert is_servable_skill(make_skill(status="archived")) is False

    def test_an_ab_arm_stays_servable(self):
        # ``is_active=True`` + ``status='ab_testing'`` is an A/B ARM —
        # it MUST stay servable.
        assert is_servable_skill(make_skill(status="ab_testing")) is True
        assert "ab_testing" in SERVING_STATUSES

    def test_a_duck_typed_candidate_is_not_treated_as_deactivated(self):
        # A file-backed project skill / a fixture carries NEITHER
        # attribute — the check must never silence a corpus it cannot
        # see.
        assert is_servable_skill(SimpleNamespace(id="pf-1", name="x")) is True

    def test_none_is_not_servable(self):
        assert is_servable_skill(None) is False


# ============================================================
# (a) the auto-search serving path
# ============================================================


class TestAutoSearchPath:
    """``inject_skills`` — the auto-search filter."""

    @pytest.mark.asyncio
    async def test_a_deactivated_body_is_absent_from_the_rendered_text(self):
        dead = make_skill(
            skill_id="dead-1",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=False,
            status="inactive",
        )
        service = make_service(
            search_service=FakeSearchService(injected=[{"skill": dead, "score": 0.9}])
        )

        text, ids = await service.inject_skills(
            "do the thing", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert DEACTIVATED_MARKER not in (text or "")
        assert ids == []

    @pytest.mark.asyncio
    async def test_a_non_serving_status_body_is_absent_from_the_rendered_text(self):
        dead = make_skill(
            skill_id="dead-2",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=True,
            status="inactive",
        )
        service = make_service(
            search_service=FakeSearchService(injected=[{"skill": dead, "score": 0.9}])
        )

        text, ids = await service.inject_skills(
            "do the thing", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert DEACTIVATED_MARKER not in (text or "")
        assert ids == []

    @pytest.mark.asyncio
    async def test_the_refusal_is_counted_and_the_tripwire_stays_zero(self):
        dead = make_skill(
            skill_id="dead-3",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=False,
        )
        service = make_service(
            search_service=FakeSearchService(injected=[{"skill": dead, "score": 0.9}])
        )

        await service.inject_skills(
            "do the thing", project_id="proj-1", instance_id="i", message_id="m"
        )

        # The upstream filter refused it …
        assert metrics.get_deactivated_refused_total() == 1
        # … and the body never reached the serve/render boundary.
        assert metrics.get_deactivated_served_total() == 0

    @pytest.mark.asyncio
    async def test_a_servable_body_is_still_rendered(self):
        live = make_skill(skill_id="live-1", content=f"# Live\n{LIVE_MARKER}")
        service = make_service(
            search_service=FakeSearchService(injected=[{"skill": live, "score": 0.9}])
        )

        text, ids = await service.inject_skills(
            "do the thing", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert LIVE_MARKER in (text or "")
        assert ids == ["live-1"]
        assert metrics.get_deactivated_refused_total() == 0
        assert metrics.get_deactivated_served_total() == 0


# ============================================================
# (b) + (e) the explicit ``<meta>``-skill serving path
# ============================================================


class TestExplicitPath:
    """``inject_explicit_skill`` — the name resolution + the gate."""

    @pytest.mark.asyncio
    async def test_a_deactivated_body_is_not_served(self):
        dead = make_skill(
            skill_id="dead-1",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=False,
            status="inactive",
        )
        repo = FakeSkillRepo({"test-pack-execution": [dead]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="test-pack-execution",
            project_id="proj-1",
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert DEACTIVATED_MARKER not in (text or "")
        assert ids == []
        assert metrics.get_deactivated_refused_total() >= 1
        assert metrics.get_deactivated_served_total() == 0

    @pytest.mark.asyncio
    async def test_the_servable_sibling_is_served_instead(self):
        dead = make_skill(
            skill_id="dead-1",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=False,
            status="inactive",
        )
        live = make_skill(
            skill_id="live-2",
            content=f"# Live\n{LIVE_MARKER}",
            is_active=True,
            status="active",
        )
        repo = FakeSkillRepo({"test-pack-execution": [live, dead]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="test-pack-execution",
            project_id="proj-1",
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert DEACTIVATED_MARKER not in (text or "")
        assert LIVE_MARKER in (text or "")
        assert ids == ["live-2"]

    @pytest.mark.asyncio
    async def test_a_non_serving_status_row_is_refused(self):
        dead = make_skill(
            skill_id="dead-3",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=True,
            status="inactive",
        )
        repo = FakeSkillRepo({"test-pack-execution": [dead]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="test-pack-execution",
            project_id="proj-1",
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert DEACTIVATED_MARKER not in (text or "")
        assert ids == []


# ============================================================
# (c) the low-match advertiser
# ============================================================


class TestLowMatchPath:
    """``low_match`` — a name whose rows are all retired is not advertised."""

    @pytest.mark.asyncio
    async def test_a_dead_name_is_not_advertised(self):
        dead = make_skill(
            skill_id="dead-1",
            name="git-commit",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=False,
            status="inactive",
        )
        repo = FakeSkillRepo({"git-commit": [dead]})
        service = make_service(
            search_service=FakeSearchService(
                low_match=[{"name": "git-commit", "score": 0.2, "description": "d"}]
            ),
            skill_repo=repo,
        )

        text, _ids = await service.inject_skills(
            "q", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert "git-commit" not in (text or "")
        assert metrics.get_deactivated_refused_total() >= 1

    @pytest.mark.asyncio
    async def test_a_live_name_is_advertised(self):
        live = make_skill(skill_id="live-1", name="git-commit")
        repo = FakeSkillRepo({"git-commit": [live]})
        service = make_service(
            search_service=FakeSearchService(
                low_match=[{"name": "git-commit", "score": 0.2, "description": "d"}]
            ),
            skill_repo=repo,
        )

        text, _ids = await service.inject_skills(
            "q", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert "git-commit" in (text or "")

    @pytest.mark.asyncio
    async def test_an_unknown_name_is_still_advertised(self):
        # No DB row at all for the name → the corpus we cannot see
        # (a file-backed project skill, an un-cloned bank template)
        # must NOT be silenced.
        service = make_service(
            search_service=FakeSearchService(
                low_match=[{"name": "file-only", "score": 0.2, "description": "d"}]
            ),
            skill_repo=FakeSkillRepo(),
        )

        text, _ids = await service.inject_skills(
            "q", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert "file-only" in (text or "")


# ============================================================
# (d) the A/B arm stays servable
# ============================================================


class TestABArmsStayServable:
    """``is_active=True`` + ``status='ab_testing'`` is a LIVE candidate."""

    @pytest.mark.asyncio
    async def test_an_ab_arm_is_rendered(self):
        arm = make_skill(
            skill_id="arm-1",
            content=f"# Arm\n{LIVE_MARKER}",
            status="ab_testing",
            ab_test_group="grp-1",
        )
        service = make_service(
            search_service=FakeSearchService(injected=[{"skill": arm, "score": 0.9}])
        )

        text, ids = await service.inject_skills(
            "q", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert LIVE_MARKER in (text or "")
        assert ids == ["arm-1"]
        assert metrics.get_deactivated_refused_total() == 0
        assert metrics.get_deactivated_served_total() == 0

    @pytest.mark.asyncio
    async def test_a_deactivated_arm_is_not_rendered(self):
        arm = make_skill(
            skill_id="arm-2",
            content=f"# Arm\n{DEACTIVATED_MARKER}",
            status="ab_testing",
            ab_test_group="grp-1",
            is_active=False,
        )
        service = make_service(
            search_service=FakeSearchService(injected=[{"skill": arm, "score": 0.9}])
        )

        text, ids = await service.inject_skills(
            "q", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert DEACTIVATED_MARKER not in (text or "")
        assert ids == []


# ============================================================
# The serve/render boundary — the fail-closed tripwire
# ============================================================


class TestRenderBoundary:
    """The last-resort guard: a non-servable body is refused + counted."""

    def test_a_non_servable_body_reaching_the_boundary_is_refused(self):
        dead = make_skill(
            skill_id="dead-1",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=False,
        )
        service = make_service()

        text = service._format_injection(
            {"injected": [{"skill": dead, "score": 1.0}], "low_match": []}
        )

        assert DEACTIVATED_MARKER not in text
        assert metrics.get_deactivated_served_total() == 1

    def test_a_servable_body_reaching_the_boundary_is_rendered(self):
        live = make_skill(skill_id="live-1", content=f"# Live\n{LIVE_MARKER}")
        service = make_service()

        text = service._format_injection(
            {"injected": [{"skill": live, "score": 1.0}], "low_match": []}
        )

        assert LIVE_MARKER in text
        assert metrics.get_deactivated_served_total() == 0

    def test_a_duck_typed_file_skill_is_rendered_at_the_boundary(self):
        # A file-backed project skill carries no ``is_active`` /
        # ``status`` attribute — it must NOT be treated as
        # deactivated.
        file_skill = SimpleNamespace(
            id="pf-abc123",
            name="file-skill",
            content=f"# File\n{LIVE_MARKER}",
            address="pf:ns:file-skill",
            source="project-file",
        )
        service = make_service()

        text = service._format_injection(
            {"injected": [{"skill": file_skill, "score": 1.0}], "low_match": []}
        )

        assert LIVE_MARKER in text
        assert metrics.get_deactivated_served_total() == 0


# ============================================================
# (f) the OTHER sources — include resolver + project-file skills
# ============================================================


class TestTheOtherSourcesAreNotTheSkillsTable:
    """The include resolver and project-file skills read a DIFFERENT source.

    (f) of the lane brief: "include resolver + project-file skills —
    verify they read ``skill_bank`` / file source NOT ``skills``;
    document N/A with evidence."

    Both are N/A for the deactivated-body defect, and the evidence is
    structural — pinned here so a future refactor that routes either
    path through the ``skills`` table turns this red instead of
    silently reopening the leak.
    """

    def test_the_include_resolver_never_reads_the_skills_table(self):
        import inspect

        from daemon.services import skill_include_resolver

        src = inspect.getsource(skill_include_resolver)
        # It resolves from the innate-skills DIRECTORY and the
        # ``skill_bank`` table — never the project-scoped ``skills``
        # table (the only table carrying is_active/status lifecycle).
        assert "innate-skills" in src
        assert "get_by_name_and_agent" in src
        assert "get_by_name_any_agent" in src
        assert "SkillRepository" not in src
        assert "SkillBankRepository" in src

    def test_a_project_file_skill_is_servable(self):
        from daemon.services.project_skill_source.model import (
            ProjectFileSkill,
        )

        file_skill = ProjectFileSkill(
            id="pf-abc123",
            address="pf:ns:file-skill",
            name="file-skill",
            description="d",
            content="# File body",
            namespace="ns",
            project_id="proj-1",
            body_path="file-skill/skill.md",
        )
        # File skills are never "deactivated" by the DB lifecycle.
        assert is_servable_skill(file_skill) is True


# ============================================================
# (e) the clone-on-miss NAME RESOLUTION
# ============================================================


class _CloneRepo:
    """Duck-typed ``SkillRepository`` double for the clone service."""

    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows
        self.created = 0

    def get_by_name(self, project_id, name, generation=0):  # noqa: D102
        for row in self.rows:
            if getattr(row, "generation", 0) == generation:
                return row
        return None

    def list_by_name(self, project_id, name):  # noqa: D102
        return list(self.rows)

    def create(self, **kwargs):  # noqa: D102
        self.created += 1
        raise AssertionError("the clone service must NOT clone over a retired row")

    def update(self, *args, **kwargs):  # noqa: D102
        raise AssertionError("no refresh is expected on the retired path")


class _BankRepo:
    """Duck-typed ``SkillBankRepository`` double (no template)."""

    def get_by_name_and_agent(self, name, agent_id):  # noqa: D102
        return None

    def get_by_name_any_agent(self, name):  # noqa: D102
        return None


class TestCloneOnMissNameResolution:
    """``clone_on_miss_sync`` never RETURNS a retired row (watch #16 root)."""

    def test_a_deactivated_generation_zero_row_is_replaced_by_the_live_sibling(self):
        from daemon.services.skill_clone_service import SkillCloneService

        dead = make_skill(skill_id="dead-1", is_active=False, status="inactive")
        dead.generation = 0
        live = make_skill(skill_id="live-2", content=f"# Live\n{LIVE_MARKER}")
        live.generation = 2
        repo = _CloneRepo([dead, live])
        clone = SkillCloneService(
            skill_repo=repo, skill_bank_repo=_BankRepo(), embedding_service=None
        )

        resolved = clone.clone_on_miss_sync(
            "test-pack-execution", "worker", "proj-1"
        )

        assert resolved is live
        assert resolved.id != "dead-1"

    def test_a_retired_row_with_no_sibling_is_refused_and_not_recloned(self):
        from daemon.services.skill_clone_service import SkillCloneService

        dead = make_skill(skill_id="dead-1", is_active=False, status="inactive")
        dead.generation = 0
        repo = _CloneRepo([dead])
        clone = SkillCloneService(
            skill_repo=repo, skill_bank_repo=_BankRepo(), embedding_service=None
        )

        resolved = clone.clone_on_miss_sync(
            "test-pack-execution", "worker", "proj-1"
        )

        assert resolved is None
        # NOT re-cloned — cloning over a retired row would resurrect it.
        assert repo.created == 0

    def test_a_servable_row_is_returned_unchanged(self):
        from daemon.services.skill_clone_service import SkillCloneService

        live = make_skill(skill_id="live-1", content=f"# Live\n{LIVE_MARKER}")
        live.generation = 0
        repo = _CloneRepo([live])
        clone = SkillCloneService(
            skill_repo=repo, skill_bank_repo=_BankRepo(), embedding_service=None
        )

        resolved = clone.clone_on_miss_sync(
            "test-pack-execution", "worker", "proj-1"
        )

        assert resolved is live


class TestTheAutoLoadSweepNeverServesARetiredBody:
    """``_clone_missing_templates_sync`` — the auto-load prompt block path.

    ``ensure_auto_load_skills_sync`` feeds ``_fetch_auto_load_skills``
    (``context_messages``), which renders the bodies straight into the
    ``[SYSTEM CONTEXT: Auto-Load Skills]`` block. It resolves
    ``generation=0`` per bank template, so a retired row would have
    been rendered — live corpus today: 0 such rows (every
    ``auto_load=true`` project row is ``(True,'active')``), i.e. the
    path is LATENT, and this pin keeps it closed.
    """

    def test_a_retired_gen0_row_is_replaced_by_the_live_sibling(self):
        from daemon.services.skill_clone_service import SkillCloneService

        dead = make_skill(skill_id="dead-1", is_active=False, status="inactive")
        dead.generation = 0
        live = make_skill(skill_id="live-2", content=f"# Live\n{LIVE_MARKER}")
        live.generation = 1
        repo = _CloneRepo([dead, live])
        clone = SkillCloneService(
            skill_repo=repo, skill_bank_repo=_BankRepo(), embedding_service=None
        )
        template = SimpleNamespace(
            name="test-pack-execution", content="# Bank", description="d",
            category="workflow", auto_load=True, id="bank-1",
        )

        rendered = clone._clone_missing_templates_sync([template], "proj-1")

        assert [r.id for r in rendered] == ["live-2"]

    def test_a_retired_gen0_row_with_no_sibling_is_skipped_not_recloned(self):
        from daemon.services.skill_clone_service import SkillCloneService

        dead = make_skill(skill_id="dead-1", is_active=False, status="inactive")
        dead.generation = 0
        repo = _CloneRepo([dead])
        clone = SkillCloneService(
            skill_repo=repo, skill_bank_repo=_BankRepo(), embedding_service=None
        )
        template = SimpleNamespace(
            name="test-pack-execution", content="# Bank", description="d",
            category="workflow", auto_load=True, id="bank-1",
        )

        rendered = clone._clone_missing_templates_sync([template], "proj-1")

        assert rendered == []
        assert repo.created == 0


# ============================================================
# F1 — the LIVE explicit path (clone service wired) is COUNTED
# ============================================================


class TestTheLiveExplicitPathIsCounted:
    """``set_clone_service`` + a retired generation-0 row.

    ``manager.py:3012`` wires the clone service into the injection
    service, so the LIVE explicit path
    (``instance_messaging`` → ``inject_explicit_skill`` →
    ``clone_on_miss_sync``) meets the retired row INSIDE the clone
    service. The refusal must be counted THERE — otherwise the
    counter reads 0 while every affected row is explicit-path, and
    ``served=0 ∧ refused=0`` reads as "no deactivated traffic".
    """

    @pytest.mark.asyncio
    async def test_the_sibling_is_served_and_the_refusal_is_counted(
        self, caplog
    ):
        from daemon.services.skill_clone_service import SkillCloneService

        dead = make_skill(
            skill_id="dead-1",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=False,
            status="inactive",
        )
        dead.generation = 0
        live = make_skill(skill_id="live-2", content=f"# Live\n{LIVE_MARKER}")
        live.generation = 2

        repo = _CloneRepo([dead, live])
        clone = SkillCloneService(
            skill_repo=repo, skill_bank_repo=_BankRepo(), embedding_service=None
        )
        service = make_service(skill_repo=repo)
        # THE WIRING the production manager performs.
        service.set_clone_service(clone)

        with caplog.at_level(logging.INFO, logger=metrics.logger.name):
            text, ids = await service.inject_explicit_skill(
                skill_name="test-pack-execution",
                project_id="proj-1",
                instance_id="i",
                message_id="m",
                agent_id="worker",
            )

        # The sibling is served …
        assert LIVE_MARKER in (text or "")
        assert ids == ["live-2"]
        # … the dead body is ABSENT …
        assert DEACTIVATED_MARKER not in (text or "")
        # … and the refusal was COUNTED (once — no double count).
        assert metrics.get_deactivated_refused_total() == 1
        # The tripwire stays at 0: the body never reached a boundary.
        assert metrics.get_deactivated_served_total() == 0
        # COUNT OWNERSHIP, pinned by the reason token: the CLONE
        # SERVICE owns the explicit path's refusal (it met the retired
        # row first) — the injection gate must not count it again.
        reasons = [
            rec.getMessage().split("reason=")[-1]
            for rec in caplog.records
            if "skill_injection_deactivated_refused_total" in rec.getMessage()
        ]
        assert reasons == ["sibling_substituted"]

    @pytest.mark.asyncio
    async def test_a_refused_explicit_skill_is_counted_once(self, caplog):
        from daemon.services.skill_clone_service import SkillCloneService

        dead = make_skill(
            skill_id="dead-3",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=False,
            status="inactive",
        )
        dead.generation = 0
        repo = _CloneRepo([dead])
        clone = SkillCloneService(
            skill_repo=repo, skill_bank_repo=_BankRepo(), embedding_service=None
        )
        service = make_service(skill_repo=repo)
        service.set_clone_service(clone)

        with caplog.at_level(logging.INFO, logger=metrics.logger.name):
            text, ids = await service.inject_explicit_skill(
                skill_name="test-pack-execution",
                project_id="proj-1",
                instance_id="i",
                message_id="m",
                agent_id="worker",
            )

        assert DEACTIVATED_MARKER not in (text or "")
        assert ids == []
        # EXACTLY ONE count: the clone service owns the explicit path's
        # refusal — the injection gate must not count it a second time.
        assert metrics.get_deactivated_refused_total() == 1
        assert metrics.get_deactivated_served_total() == 0
        reasons = [
            rec.getMessage().split("reason=")[-1]
            for rec in caplog.records
            if "skill_injection_deactivated_refused_total" in rec.getMessage()
        ]
        assert reasons == ["clone_on_miss_non_servable"]


# ============================================================
# F2 — the auto-load render boundary (the tripwire's bypass)
# ============================================================


class TestTheAutoLoadRenderBoundary:
    """``_build_auto_load_block`` renders ``_skill.content`` DIRECTLY.

    It bypasses the injection service's ``_format_injection``, so it
    is a SECOND serve/render boundary — a tripwire with a bypass is
    the defect class this lane exists to close.
    """

    @pytest.mark.asyncio
    async def test_a_deactivated_auto_load_body_is_absent_and_counted(self):
        from unittest.mock import patch

        from daemon.services import context_messages

        dead = SimpleNamespace(
            id="dead-1",
            name="auto-skill",
            content=f"# Retired\n{DEACTIVATED_MARKER}",
            is_active=False,
            status="inactive",
        )

        async def _fake_fetch(**kwargs):
            return ([dead], ["dead-1"])

        agent_meta = SimpleNamespace(id="developer")

        with patch.object(
            context_messages, "_fetch_auto_load_skills", side_effect=_fake_fetch
        ):
            msg = await context_messages._build_auto_load_block(
                agent_meta=agent_meta,
                instance_id="inst-1",
                project_id="proj-1",
                manager=SimpleNamespace(),
                instance_repository=None,
            )

        body = getattr(msg, "content", "") or ""
        assert DEACTIVATED_MARKER not in body
        # The tripwire fired: a non-servable body reached the boundary.
        assert metrics.get_deactivated_served_total() == 1

    @pytest.mark.asyncio
    async def test_a_servable_auto_load_body_is_rendered(self):
        from unittest.mock import patch

        from daemon.services import context_messages

        live = SimpleNamespace(
            id="live-1",
            name="auto-skill",
            content=f"# Live\n{LIVE_MARKER}",
            is_active=True,
            status="active",
        )

        async def _fake_fetch(**kwargs):
            return ([live], ["live-1"])

        agent_meta = SimpleNamespace(id="developer")

        with patch.object(
            context_messages, "_fetch_auto_load_skills", side_effect=_fake_fetch
        ):
            msg = await context_messages._build_auto_load_block(
                agent_meta=agent_meta,
                instance_id="inst-1",
                project_id="proj-1",
                manager=SimpleNamespace(),
                instance_repository=None,
            )

        body = getattr(msg, "content", "") or ""
        assert LIVE_MARKER in body
        assert metrics.get_deactivated_served_total() == 0


# ============================================================
# F3 — a DECLARED DISPOSITION is not a deactivation
# ============================================================


class TestADeclaredDispositionIsNotADeactivation:
    """An ACTIVE row excluded by DECLARATION is never counted as deactivated.

    The plan-verifier tooling artifact
    (``skill_deactivation_manifest.DECLARED_DISPOSITIONS``) is ACTIVE —
    it is simply not a skill. Counting it as "deactivated" mislabels a
    healthy row, so it gets its own counter and reason token.
    """

    @pytest.mark.asyncio
    async def test_an_excluded_but_active_row_is_not_counted_as_deactivated(self):
        excluded = make_skill(
            skill_id="c0c427a0-1111-2222-3333-444444444444",
            name="adversarial-plan-ledger-verification",
            content=f"# Tooling artifact\n{DEACTIVATED_MARKER}",
            is_active=True,
            status="active",
        )
        repo = FakeSkillRepo({"adversarial-plan-ledger-verification": [excluded]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="adversarial-plan-ledger-verification",
            project_id="proj-1",
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert DEACTIVATED_MARKER not in (text or "")
        assert ids == []
        # NOT a deactivation …
        assert metrics.get_deactivated_refused_total() == 0
        # … its own counter.
        assert metrics.get_declaration_excluded_total() == 1
