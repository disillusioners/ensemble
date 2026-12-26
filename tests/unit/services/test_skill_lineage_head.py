"""The lineage-head resolver — MAX-VERSION across scopes.

The resolver is a PURE function over candidate rows so it is unit-testable
without a DB. The repository cross-scope lister is exercised against an
in-memory SQLite engine so the "a row in ANOTHER project scope IS
considered" leg is a real end-to-end proof, not a mock-only assertion.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlmodel import SQLModel, create_engine
from sqlalchemy.pool import StaticPool

from daemon.repositories.skill.models import Skill
from daemon.repositories.skill.repository import SkillRepository
from daemon.services import skill_lineage_head as head_mod
from daemon.services.skill_lineage_head import (
    HeadCandidate,
    HeadResolutionError,
    NO_CROSS_SCOPE_LISTER,
    NO_REPOSITORY,
    READ_FAILED,
    build_candidate,
    compare_versions,
    parse_frontmatter_version,
    render_stale_version_marker,
    resolve_lineage_head,
    resolve_head_for_name,
    version_sort_key,
)


# ============================================================
# Fixtures / doubles
# ============================================================


@pytest.fixture
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture
def skill_repo(engine):
    return SkillRepository(engine)


def _skill(
    *,
    skill_id: str = "skill-1",
    name: str = "resource-threshold-response",
    content: str = "---\nversion: 1.1.0\n---\n# Body\n",
    project_id: str | None = "proj-a",
    generation: int = 0,
    is_active: bool = True,
    status: str = "active",
    created_at: str | None = None,
) -> SimpleNamespace:
    if created_at is None:
        created_at = datetime.now(timezone.utc).isoformat()
    return SimpleNamespace(
        id=skill_id,
        name=name,
        content=content,
        project_id=project_id,
        generation=generation,
        is_active=is_active,
        status=status,
        created_at=created_at,
    )


def _bank(
    *,
    bank_id: str = "bank-1",
    name: str = "resource-threshold-response",
    content: str = "---\nversion: 1.1.0\n---\n# Body\n",
    created_at: str | None = None,
    template_version: str = "1.1.0",
) -> SimpleNamespace:
    if created_at is None:
        created_at = datetime.now(timezone.utc).isoformat()
    return SimpleNamespace(
        id=bank_id,
        name=name,
        content=content,
        created_at=created_at,
        template_version=template_version,
    )


# ============================================================
# Version parsing
# ============================================================


class TestVersionParsing:
    def test_reads_the_version_key_from_frontmatter(self):
        content = "---\nversion: 1.2.2\n---\n# Body\n"
        assert parse_frontmatter_version(content) == "1.2.2"

    def test_returns_none_when_there_is_no_frontmatter(self):
        assert parse_frontmatter_version("# Body\nno frontmatter\n") is None

    def test_returns_none_when_the_frontmatter_has_no_version_key(self):
        content = "---\ncategory: maintenance\n---\n# Body\n"
        assert parse_frontmatter_version(content) is None

    def test_returns_none_for_malformed_frontmatter_and_never_raises(self):
        content = "---\nversion: [unclosed\n---\n# Body\n"
        assert parse_frontmatter_version(content) is None

    def test_returns_none_for_empty_or_non_string_content(self):
        assert parse_frontmatter_version(None) is None
        assert parse_frontmatter_version("") is None
        assert parse_frontmatter_version(42) is None

    def test_strips_quotes_around_the_version(self):
        content = '---\nversion: "1.2.0"\n---\n# Body\n'
        assert parse_frontmatter_version(content) == "1.2.0"

    def test_preserves_a_numeric_looking_version_without_yaml_coercion(self):
        # ``1.10`` would be coerced by YAML to the float 1.1; the
        # resolver must see the literal ``1.10``.
        content = "---\nversion: 1.10\n---\n# Body\n"
        assert parse_frontmatter_version(content) == "1.10"

    def test_rejects_a_garbage_version_shape(self):
        content = "---\nversion: draft\n---\n# Body\n"
        assert parse_frontmatter_version(content) is None

    def test_strips_an_inline_comment(self):
        content = "---\nversion: 1.2.2  # latest\n---\n# Body\n"
        assert parse_frontmatter_version(content) == "1.2.2"


# ============================================================
# Version comparison
# ============================================================


class TestVersionComparison:
    def test_compares_numerically_not_lexically(self):
        assert version_sort_key("1.10.0") > version_sort_key("1.9.0")
        assert compare_versions("1.10.0", "1.9.0") == 1

    def test_treats_missing_trailing_components_as_zero(self):
        assert version_sort_key("1.2") == version_sort_key("1.2.0")
        assert compare_versions("1.2", "1.2.0") == 0

    def test_strictly_less_and_strictly_greater(self):
        assert compare_versions("1.1.0", "1.2.2") == -1
        assert compare_versions("1.2.2", "1.1.0") == 1
        assert compare_versions("1.1.0", "1.1.0") == 0

    def test_non_numeric_version_sorts_below_numeric(self):
        assert version_sort_key("1.1.0-rc1") < version_sort_key("1.1.0")
        assert compare_versions("1.1.0-rc1", "1.1.0") == -1


# ============================================================
# Pure resolution
# ============================================================


class TestResolveLineageHead:
    def test_the_head_is_the_max_version_across_scopes(self):
        # Project scope A (injected) carries 1.1.0; the default scope
        # carries 1.2.2. The head must be 1.2.2 — not the highest
        # generation number.
        injected = _skill(skill_id="proj-a-gen0", content="---\nversion: 1.1.0\n---\n", generation=0)
        head = _skill(skill_id="default-gen3", content="---\nversion: 1.2.2\n---\n", generation=3, created_at="2026-01-02T00:00:00+00:00")
        mid = _skill(skill_id="default-gen1", content="---\nversion: 1.2.0\n---\n", generation=1, created_at="2026-01-01T00:00:00+00:00")
        res = resolve_lineage_head([
            build_candidate(injected, "skill"),
            build_candidate(head, "skill"),
            build_candidate(mid, "skill"),
        ])
        assert res is not None
        assert res.version == "1.2.2"
        assert res.skill_id == "default-gen3"

    def test_the_inversion_case_gen0_with_a_newer_version_wins(self):
        # A newer revision was seeded into generation 0. That gen-0 row
        # IS the head even though generation 3 still carries an older
        # version. MAX-VERSION, not MAX-GENERATION.
        gen0_new = _skill(skill_id="gen0-new", content="---\nversion: 1.3.0\n---\n", generation=0)
        gen3_old = _skill(skill_id="gen3-old", content="---\nversion: 1.2.2\n---\n", generation=3)
        res = resolve_lineage_head([
            build_candidate(gen0_new, "skill"),
            build_candidate(gen3_old, "skill"),
        ])
        assert res is not None
        assert res.version == "1.3.0"
        assert res.skill_id == "gen0-new"

    def test_only_gen_0_exists_means_the_head_is_the_injected_row(self):
        only = _skill(skill_id="only-gen0", content="---\nversion: 1.1.0\n---\n", generation=0)
        res = resolve_lineage_head([build_candidate(only, "skill")])
        assert res is not None
        assert res.skill_id == "only-gen0"
        assert res.version == "1.1.0"

    def test_no_candidates_means_no_head(self):
        assert resolve_lineage_head([]) is None

    def test_a_candidate_with_an_unparseable_version_is_excluded(self):
        good = _skill(skill_id="good", content="---\nversion: 1.2.0\n---\n", generation=0)
        bad = _skill(skill_id="bad", content="# No frontmatter at all\n", generation=99)
        res = resolve_lineage_head([
            build_candidate(good, "skill"),
            build_candidate(bad, "skill"),
        ])
        # build_candidate returns None for the bad row → it never wins.
        assert res is not None
        assert res.skill_id == "good"
        assert res.version == "1.2.0"

    def test_a_row_in_another_project_scope_is_considered(self):
        # The cross-scope case is the bug. The default-scope row must
        # be visible even though the injected row lives in a project
        # scope.
        a = _skill(skill_id="proj-a", content="---\nversion: 1.1.0\n---\n", generation=0)
        b = _skill(skill_id="proj-default", content="---\nversion: 1.2.2\n---\n", generation=3)
        res = resolve_lineage_head([build_candidate(a, "skill"), build_candidate(b, "skill")])
        assert res is not None
        assert res.skill_id == "proj-default"

    def test_the_bank_template_is_considered(self):
        skill = _skill(skill_id="proj-gen0", content="---\nversion: 1.1.0\n---\n", generation=0)
        bank = _bank(bank_id="bank-newer", content="---\nversion: 1.5.0\n---\n", created_at="2026-02-02T00:00:00+00:00")
        res = resolve_lineage_head([
            build_candidate(skill, "skill"),
            build_candidate(bank, "skill_bank"),
        ])
        assert res is not None
        assert res.version == "1.5.0"
        assert res.skill_id == "bank-newer"
        assert res.source == "skill_bank"

    def test_ties_break_by_generation_desc(self):
        a = _skill(skill_id="gen-0", content="---\nversion: 1.2.0\n---\n", generation=0, created_at="2026-01-01T00:00:00+00:00")
        b = _skill(skill_id="gen-3", content="---\nversion: 1.2.0\n---\n", generation=3, created_at="2026-01-01T00:00:00+00:00")
        res = resolve_lineage_head([build_candidate(a, "skill"), build_candidate(b, "skill")])
        assert res.skill_id == "gen-3"

    def test_ties_break_by_created_at_desc(self):
        a = _skill(skill_id="older", content="---\nversion: 1.2.0\n---\n", generation=3, created_at="2026-01-01T00:00:00+00:00")
        b = _skill(skill_id="newer", content="---\nversion: 1.2.0\n---\n", generation=3, created_at="2026-02-02T00:00:00+00:00")
        res = resolve_lineage_head([build_candidate(a, "skill"), build_candidate(b, "skill")])
        assert res.skill_id == "newer"

    def test_ties_break_by_id_asc(self):
        a = _skill(skill_id="z-id", content="---\nversion: 1.2.0\n---\n", generation=3, created_at="2026-01-01T00:00:00+00:00")
        b = _skill(skill_id="a-id", content="---\nversion: 1.2.0\n---\n", generation=3, created_at="2026-01-01T00:00:00+00:00")
        res = resolve_lineage_head([build_candidate(a, "skill"), build_candidate(b, "skill")])
        assert res.skill_id == "a-id"


# ============================================================
# Repository: cross-scope lister (real SQLite)
# ============================================================


class TestListByNameAllScopes:
    def test_returns_rows_from_every_project_scope(self, skill_repo):
        # Two scopes carry the same name — both must come back.
        from daemon.repositories.skill.models import Skill

        s1 = Skill(name="alpha", content="---\nversion: 1.1.0\n---\n", project_id="proj-a", generation=0)
        s2 = Skill(name="alpha", content="---\nversion: 1.2.0\n---\n", project_id="proj-b", generation=3)
        expected_ids = {s1.id, s2.id}
        with __import__("sqlmodel").Session(skill_repo.engine) as session:
            session.add(s1); session.add(s2); session.commit()

        rows = skill_repo.list_by_name_all_scopes("alpha")
        ids = {r.id for r in rows}
        assert ids == expected_ids

    def test_does_not_filter_on_status_or_is_active(self, skill_repo):
        from daemon.repositories.skill.models import Skill
        from sqlmodel import Session as S

        active = Skill(name="beta", content="---\nversion: 1.1.0\n---\n", project_id="p", is_active=True, status="active", generation=0)
        retired = Skill(name="beta", content="---\nversion: 1.2.0\n---\n", project_id="p", is_active=False, status="inactive", generation=1)
        expected_ids = {active.id, retired.id}
        with S(skill_repo.engine) as session:
            session.add(active); session.add(retired); session.commit()

        rows = skill_repo.list_by_name_all_scopes("beta")
        ids = {r.id for r in rows}
        assert ids == expected_ids

    def test_returns_empty_for_an_unknown_name(self, skill_repo):
        assert skill_repo.list_by_name_all_scopes("does-not-exist") == []

    def test_project_scoped_lister_is_unchanged(self, skill_repo):
        # Sanity: the pre-existing project-scoped method still filters.
        from daemon.repositories.skill.models import Skill
        from sqlmodel import Session as S

        a = Skill(name="gamma", content="x", project_id="p1", generation=0)
        b = Skill(name="gamma", content="x", project_id="p2", generation=0)
        expected_a, expected_b = a.id, b.id
        with S(skill_repo.engine) as session:
            session.add(a); session.add(b); session.commit()

        assert {r.id for r in skill_repo.list_by_name("p1", "gamma")} == {expected_a}
        assert {r.id for r in skill_repo.list_by_name("p2", "gamma")} == {expected_b}
        assert {r.id for r in skill_repo.list_by_name_all_scopes("gamma")} == {expected_a, expected_b}


# ============================================================
# Head resolution via the repository (end-to-end cross-scope)
# ============================================================


class TestHeadResolutionAcrossScopes:
    def test_the_head_lives_in_another_scope(self, skill_repo):
        from daemon.repositories.skill.models import Skill

        injected = Skill(
            name="threshold", content="---\nversion: 1.1.0\n---\n", project_id="proj-a", generation=0,
            created_at="2026-01-01T00:00:00+00:00",
        )
        head = Skill(
            name="threshold", content="---\nversion: 1.2.2\n---\n", project_id="proj-default", generation=3,
            created_at="2026-01-03T00:00:00+00:00",
        )
        head_id = head.id
        with __import__("sqlmodel").Session(skill_repo.engine) as session:
            session.add(injected); session.add(head); session.commit()

        rows = skill_repo.list_by_name_all_scopes("threshold")
        h = resolve_lineage_head([build_candidate(r, "skill") for r in rows])
        assert h is not None
        assert h.version == "1.2.2"
        assert h.skill_id == head_id

    def test_resolve_head_for_name_without_the_lister_raises_typed_error(self):
        class _BadRepo:
            pass

        with pytest.raises(HeadResolutionError) as exc_info:
            resolve_head_for_name(
                "x", skill_repo=_BadRepo(), skill_bank_repo=None
            )
        assert exc_info.value.reason == NO_CROSS_SCOPE_LISTER

    def test_resolve_head_for_name_no_repository_raises(self):
        with pytest.raises(HeadResolutionError) as exc_info:
            resolve_head_for_name(
                "x", skill_repo=None, skill_bank_repo=None
            )
        assert exc_info.value.reason == NO_REPOSITORY

    def test_resolve_head_for_name_raising_lister_raises_read_failed(self):
        class _RaisingRepo:
            def list_by_name_all_scopes(self, name):
                raise RuntimeError("boom")

        with pytest.raises(HeadResolutionError) as exc_info:
            resolve_head_for_name(
                "x", skill_repo=_RaisingRepo(), skill_bank_repo=None
            )
        assert exc_info.value.reason == READ_FAILED

    def test_resolve_head_for_name_raising_bank_getter_raises_read_failed(self):
        class _Repo:
            def list_by_name_all_scopes(self, name):
                return []

        class _Bank:
            def get_by_name_any_agent(self, name):
                raise RuntimeError("bank boom")

        with pytest.raises(HeadResolutionError) as exc_info:
            resolve_head_for_name(
                "x", skill_repo=_Repo(), skill_bank_repo=_Bank()
            )
        assert exc_info.value.reason == READ_FAILED

    def test_resolve_head_for_name_empty_lister_returns_none(self):
        class _Repo:
            def list_by_name_all_scopes(self, name):
                return []

        result = resolve_head_for_name(
            "x", skill_repo=_Repo(), skill_bank_repo=None
        )
        assert result is None

    def test_resolve_head_for_name_unparseable_rows_returns_none(self):
        class _Repo:
            def list_by_name_all_scopes(self, name):
                return [SimpleNamespace(
                    id="r1", name="x", content="# no frontmatter\n",
                    project_id="p", generation=0, created_at="2026-01-01T00:00:00",
                )]

        result = resolve_head_for_name(
            "x", skill_repo=_Repo(), skill_bank_repo=None
        )
        assert result is None
