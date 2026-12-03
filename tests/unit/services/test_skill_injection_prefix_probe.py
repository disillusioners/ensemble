"""THE PRE-FIX PROBE — counter-free, runnable on the PRE-FIX tree.

WHY THIS FILE EXISTS (S1 revision #1, F7)
----------------------------------------

The lane's red-on-pre-fix proof must be REPRODUCIBLE by anyone. The
first attempt was not: the committed packs import
``daemon.services.skill_injection_metrics`` (the NEW counters module),
so copying them onto the pre-fix tree produced COLLECTION ERRORS
rather than a red run.

THIS file is the counter-free probe: it imports NOTHING that the
pre-fix tree lacks — no counters module, no ``is_servable_skill`` —
only symbols that existed before the fix
(``SkillInjectionService``, ``SkillCloneService`` and stdlib). Its
assertions are the DISCRIMINATING ones: a retired body must be ABSENT
from the rendered injection text, and a live sibling must be served
instead.

THE RECIPE (no patch, no copy of the new modules)::

    git worktree add --detach /tmp/sdt-prefix 6b79cc900
    cp tests/unit/services/test_skill_injection_prefix_probe.py \\
       /tmp/sdt-prefix/tests/unit/services/
    cd /tmp/sdt-prefix
    pytest tests/unit/services/test_skill_injection_prefix_probe.py -q
    # => RED on the pre-fix tree (the retired body IS served)

On the FIXED tree the same file is GREEN — that is the point: it is
one file, two verdicts, no machinery.

The file is deliberately NOT wired into the fix's own counters: it
asserts BEHAVIOUR (what is rendered), never counter values, so it
cannot be satisfied by a counter bump.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from daemon.services.skill_clone_service import SkillCloneService
from daemon.services.skill_injection_service import SkillInjectionService

DEACTIVATED_MARKER = "DEACTIVATED-BODY-MARKER"
LIVE_MARKER = "LIVE-BODY-MARKER"


# ============================================================
# Doubles — only what the PRE-FIX tree already supports
# ============================================================


def _row(
    sid: str,
    content: str,
    *,
    name: str = "test-pack-execution",
    is_active: Any = True,
    status: Any = "active",
    generation: int = 0,
) -> SimpleNamespace:
    """A stand-in for a :class:`Skill` row."""
    return SimpleNamespace(
        id=sid,
        name=name,
        description="d",
        content=content,
        project_id="proj-1",
        is_active=is_active,
        status=status,
        ab_test_group=None,
        generation=generation,
        lineage_origin="bank_clone",
        category="workflow",
        auto_load=False,
    )


class _Search:
    """Duck-typed ``SkillSearchService`` double."""

    def __init__(self, injected=None, low_match=None) -> None:
        self.injected = list(injected or [])
        self.low_match = list(low_match or [])

    async def search(self, *args, **kwargs):  # noqa: D102
        return {
            "injected": list(self.injected),
            "low_match": list(self.low_match),
        }


class _AbRepo:
    """Duck-typed ``SkillABTestRepository`` double (no open A/B test)."""

    def get_by_group(self, group):  # noqa: D102
        return None

    def increment_comparison(self, group):  # noqa: D102
        return None


class _Repo:
    """Duck-typed ``SkillRepository`` double.

    Exposes BOTH name reads (``get_active_variant`` — the pre-fix
    lookup — and ``list_by_name`` — the lifecycle-aware read the fix
    introduced) with CONSISTENT data, so the same double drives both
    trees.
    """

    def __init__(self, rows=None) -> None:
        self.rows = list(rows or [])
        self.created = 0

    def list_by_name(self, project_id, name):  # noqa: D102
        return [r for r in self.rows if r.name == name]

    def get_by_name(self, project_id, name, generation=0):  # noqa: D102
        for row in self.rows:
            if row.name == name and row.generation == generation:
                return row
        return None

    def get_active_variant(self, project_id, name):  # noqa: D102
        for row in self.rows:
            if row.name == name and row.is_active is True:
                return row
        return None

    def get_ab_variants(self, ab_test_group):  # noqa: D102
        return []

    def create(self, **kwargs):  # noqa: D102
        self.created += 1
        raise AssertionError(
            "the clone service must NOT clone over a retired row"
        )

    def update(self, *args, **kwargs):  # noqa: D102
        raise AssertionError("no refresh is expected on the retired path")


class _Bank:
    """Duck-typed ``SkillBankRepository`` double (no template)."""

    def get_by_name_and_agent(self, name, agent_id):  # noqa: D102
        return None

    def get_by_name_any_agent(self, name):  # noqa: D102
        return None

    def get_auto_load_by_agent(self, agent_id):  # noqa: D102
        return []


class _Config:
    max_inject_skills = 2


def _service(search=None, repo=None) -> SkillInjectionService:
    return SkillInjectionService(
        search_service=search if search is not None else _Search(),
        config=_Config(),
        ab_test_repo=_AbRepo(),
        skill_repo=repo if repo is not None else _Repo(),
    )


# ============================================================
# The probe legs
# ============================================================


class TestTheAutoSearchPath:
    """(a) the auto-search serving path."""

    @pytest.mark.asyncio
    async def test_a_deactivated_body_is_never_rendered(self):
        dead = _row(
            "dead-1", f"# Retired\n{DEACTIVATED_MARKER}", is_active=False,
            status="inactive",
        )
        service = _service(
            search=_Search(injected=[{"skill": dead, "score": 0.9}])
        )

        text, ids = await service.inject_skills(
            "q", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert DEACTIVATED_MARKER not in (text or ""), (
            f"a DEACTIVATED body was served: {text!r}"
        )
        assert ids == []

    @pytest.mark.asyncio
    async def test_a_non_serving_status_body_is_never_rendered(self):
        dead = _row(
            "dead-2", f"# Retired\n{DEACTIVATED_MARKER}", is_active=True,
            status="inactive",
        )
        service = _service(
            search=_Search(injected=[{"skill": dead, "score": 0.9}])
        )

        text, ids = await service.inject_skills(
            "q", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert DEACTIVATED_MARKER not in (text or ""), (
            f"a NON-SERVING-status body was served: {text!r}"
        )
        assert ids == []


class TestTheExplicitPath:
    """(b)+(e) the explicit ``<meta>``-skill serving path."""

    @pytest.mark.asyncio
    async def test_a_deactivated_body_is_never_served(self):
        dead = _row(
            "dead-3", f"# Retired\n{DEACTIVATED_MARKER}", is_active=False,
            status="inactive",
        )
        service = _service(repo=_Repo([dead]))

        text, ids = await service.inject_explicit_skill(
            skill_name="test-pack-execution",
            project_id="proj-1",
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert DEACTIVATED_MARKER not in (text or ""), (
            f"a DEACTIVATED body was served: {text!r}"
        )
        assert ids == []

    @pytest.mark.asyncio
    async def test_the_servable_sibling_is_served_instead(self):
        dead = _row(
            "dead-4", f"# Retired\n{DEACTIVATED_MARKER}", is_active=False,
            status="inactive",
        )
        live = _row(
            "live-2", f"# Live\n{LIVE_MARKER}", generation=2,
        )
        service = _service(repo=_Repo([live, dead]))

        text, ids = await service.inject_explicit_skill(
            skill_name="test-pack-execution",
            project_id="proj-1",
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert DEACTIVATED_MARKER not in (text or ""), (
            f"a DEACTIVATED body was served: {text!r}"
        )
        assert LIVE_MARKER in (text or ""), (
            f"the SERVABLE sibling was not served: {text!r}"
        )
        assert ids == ["live-2"]


class TestTheLowMatchAdvertiser:
    """(c) a name whose rows are all retired must not be advertised."""

    @pytest.mark.asyncio
    async def test_a_dead_name_is_not_advertised(self):
        dead = _row(
            "dead-5", f"# Retired\n{DEACTIVATED_MARKER}", name="git-commit",
            is_active=False, status="inactive",
        )
        service = _service(
            search=_Search(
                low_match=[
                    {"name": "git-commit", "score": 0.2, "description": "d"}
                ]
            ),
            repo=_Repo([dead]),
        )

        text, _ids = await service.inject_skills(
            "q", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert "git-commit" not in (text or ""), (
            f"a RETIRED name was advertised: {text!r}"
        )


class TestTheNameResolution:
    """(e) the clone-on-miss name resolution."""

    def test_clone_on_miss_never_returns_a_deactivated_body(self):
        dead = _row(
            "dead-6", f"# Retired\n{DEACTIVATED_MARKER}", is_active=False,
            status="inactive",
        )
        live = _row("live-3", f"# Live\n{LIVE_MARKER}", generation=2)
        repo = _Repo([dead, live])
        clone = SkillCloneService(
            skill_repo=repo, skill_bank_repo=_Bank(), embedding_service=None
        )

        resolved = clone.clone_on_miss_sync(
            "test-pack-execution", "worker", "proj-1"
        )

        assert resolved is not None, (
            "clone-on-miss resolved NOTHING (a live sibling exists)"
        )
        assert DEACTIVATED_MARKER not in (getattr(resolved, "content", "") or ""), (
            f"clone-on-miss RETURNED the deactivated body: {resolved!r}"
        )
        assert LIVE_MARKER in (getattr(resolved, "content", "") or "")

    def test_clone_on_miss_refuses_when_every_row_is_retired(self):
        dead = _row(
            "dead-7", f"# Retired\n{DEACTIVATED_MARKER}", is_active=False,
            status="inactive",
        )
        repo = _Repo([dead])
        clone = SkillCloneService(
            skill_repo=repo, skill_bank_repo=_Bank(), embedding_service=None
        )

        resolved = clone.clone_on_miss_sync(
            "test-pack-execution", "worker", "proj-1"
        )

        assert resolved is None, (
            f"clone-on-miss RETURNED a retired row: {resolved!r}"
        )
        assert repo.created == 0, (
            "the service re-cloned over a retired row (resurrection)"
        )
