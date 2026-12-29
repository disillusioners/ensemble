"""SEAM 2 — the EXPLICIT-LOAD STALE-BODY GUARD (WARN MODE).

WHAT THIS FILE PINS
-------------------
The guard that observes the explicit-load path (``<meta>`` /
``load_skill``) and reports — NEVER refuses — when the body it is
about to serve is not the SCOPE-LOCAL SERVABLE HEAD of that skill
name.

The shapes that matter, and why each one is its own test:

* **mismatch by generation** — the served row is an older generation
  than the scope-local servable head. This is the carrier's
  ``generation=0`` pin made visible.
* **mismatch by digest at an IDENTICAL generation** — the backstop leg.
  The DB's unique constraint (``uq_skills_project_name_gen``) makes
  two rows at one generation impossible, so the leg is exercised on a
  hand-built head: it is the defense-in-depth that would fire if the
  constraint ever changed.
* **the version-equal-but-body-different shape** — the shape the
  pre-existing version-only guard is BLIND to
  (``compare_versions("1.2.0", "1.2.0") >= 0`` ⇒ "not behind head" ⇒
  SILENT, while the body is a fraction of the head's). 32 of the 37
  measured real mismatches carry no parseable ``version:`` at all.
* **``head_unresolvable``** — NOT a mismatch. No head could be
  established ⇒ the guard says so and stays quiet.
* **unversioned** — NOT a mismatch by itself. A corpus fact (512 of
  676 served bodies), surfaced as its own FIELD.
* **servable-not-max** (the 6-family trap) — the highest in-scope
  generation is NOT servable while a lower servable sibling is the
  one served ⇒ NOT a mismatch. ``max(generation)`` would be wrong.
* **cross-scope immunity** (the 94-family trap) — another project's
  higher generation must NOT produce a mismatch. ``skills.name`` is
  non-unique BY DESIGN; another project's row is that project's
  skill, never a newer revision of this one.
* **placement** — the guard is reached from EVERY explicit-load class
  (the ``pf:`` file-canon branch, the bare-name file-source branch
  and the DB-row branch). Two of the three RETURN BEFORE the DB
  resolution, so a guard placed after them would never see them.
* **the guard refusing to refuse** — the load is byte-identical with
  and without the guard: the same row is served, the same text is
  rendered, the same ids come back.
* **the destructive registry** — the CLASS-LEVEL registry in
  ``scripts/maintenance/disk_class_budget.py`` is the source of truth
  and is READ, never copied; the skill → ``class_key`` map is the
  piece the registry does not carry; every mapped ``class_key`` must
  actually exist in the registry; the UNCLASSIFIED group and the
  UNKNOWN-WITH-IDIOMS group are reported distinctly and never
  refused.

TEST HYGIENE
------------
No store contact, no manager/app construction, no daemon boot. Every
double is a local ``SimpleNamespace`` / small class. No live-shaped
(HOME-derived) path is resolved anywhere in this file.
"""

from __future__ import annotations

import ast
import inspect
import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from daemon.services import skill_injection_service as injection_module
from daemon.services.skill_injection_service import SkillInjectionService
from daemon.services.skill_load_head_guard import (
    DESTRUCTIVE_CAPABILITY_UNCLASSIFIED,
    DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS,
    DESTRUCTIVE_CLASSIFICATION_DELEGATING,
    DESTRUCTIVE_CLASSIFICATION_EXECUTES,
    DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED,
    DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS,
    DESTRUCTIVE_SKILL_CLASS_DELEGATING,
    DESTRUCTIVE_SKILL_CLASS_EXECUTES,
    EXECUTABILITY_NOT_IN_REGISTRY,
    EXECUTABILITY_UNRESOLVED_BY_SEAM,
    HEAD_SCOPE_OTHER_PROJECT,
    HEAD_SCOPE_SAME_SCOPE,
    HEAD_SCOPE_SYSTEM_DEFAULT,
    LOAD_CLASS_DB_ROW,
    LOAD_CLASS_FILE_SOURCE,
    LOAD_CLASS_PF_FILE_CANON,
    MISMATCH_DIGEST,
    MISMATCH_GENERATION,
    OUTCOME_AB_ARM_ALLOCATION,
    OUTCOME_BODY_IDENTICAL,
    OUTCOME_CROSS_SCOPE_ISOLATION,
    OUTCOME_ERROR,
    OUTCOME_HEAD_UNRESOLVABLE,
    OUTCOME_MATCH,
    OUTCOME_MISMATCH,
    PROTECTION_MARKERS_STATUS_RESOLVED,
    PROTECTION_MARKERS_STATUS_UNRESOLVED,
    PROTECTION_MARKERS_UNRESOLVED_BY_SEAM,
    REASON_CROSS_SCOPE_ISOLATION,
    SKILL_STALE_DESTRUCTIVE_HEAD,
    HeadGuardReport,
    ScopeLocalHead,
    bare_skill_name,
    body_digest,
    check_explicit_load_head,
    class_executability,
    classify_destructive_capability,
    compare_served_to_head,
    destructive_class_keys,
    get_head_mismatch_total,
    get_stale_destructive_refusal_total,
    load_disk_class_registry,
    load_protection_markers,
    missing_protection_markers,
    protection_markers_status,
    reset_head_mismatch_total,
    reset_stale_destructive_refusal_total,
    resolve_head_with_scope_class,
    resolve_scope_local_servable_head,
    system_default_project_id,
)
from daemon.services.skill_lineage_head import compare_versions
from daemon.services.skill_head_selection import (
    ACTION_SERVE_SERVED,
    REASON_COHORT_FORWARD,
    resolve_for_serving,
)

PROJECT = "83da04de-a410-4fb5-9e92-251a99d28a52"
OTHER_PROJECT = "71931ae0-0000-0000-0000-000000000000"

#: The ``__system_default__`` scope id — read from the repo's own
#: constants (never a fresh literal in this file either).
SYSTEM_DEFAULT = system_default_project_id()

#: The class-level registry this seam READS (never copies).
CLASS_REGISTRY_PATH = (
    Path(__file__).resolve().parents[3]
    / "scripts"
    / "maintenance"
    / "disk_class_budget.py"
)

#: The checked-in protection-marker spec — the SINGLE SOURCE of the
#: marker strings (the daemon module holds no copy of them).
MARKER_SPEC_PATH = (
    Path(__file__).resolve().parents[3]
    / "daemon"
    / "services"
    / "skill_load_head_guard_markers.json"
)


# ============================================================
# Doubles
# ============================================================


def make_skill(
    *,
    skill_id: str = "row-0",
    name: str = "lane-disk-sweep",
    content: str = "# Body\n",
    project_id: str | None = PROJECT,
    generation: int = 0,
    is_active: Any = True,
    status: Any = "active",
    ab_test_group: str | None = None,
    created_at: str = "2026-12-01T00:00:00",
) -> SimpleNamespace:
    """A stand-in for a :class:`Skill` row (real attribute semantics)."""
    return SimpleNamespace(
        id=skill_id,
        name=name,
        description="desc",
        content=content,
        project_id=project_id,
        generation=generation,
        is_active=is_active,
        status=status,
        ab_test_group=ab_test_group,
        created_at=created_at,
    )


def make_head(
    *,
    skill_id: str = "head-1",
    name: str = "lane-disk-sweep",
    content: str = "# Head body\n",
    project_id: str | None = PROJECT,
    generation: int = 1,
    version: str | None = None,
    ab_test_group: str = "",
) -> ScopeLocalHead:
    """A hand-built head — for the comparison legs the RESOLVER cannot
    produce from the DB (one row per generation, by the unique
    constraint)."""
    return ScopeLocalHead(
        skill_id=skill_id,
        name=name,
        project_id=project_id,
        generation=generation,
        version=version,
        digest=body_digest(content),
        ab_test_group=ab_test_group,
    )


def versioned(text: str, version: str) -> str:
    """A body carrying a parseable ``version:`` frontmatter."""
    return f"---\nversion: {version}\n---\n{text}"


class FakeSkillRepo:
    """Duck-typed ``SkillRepository`` double — SCOPE-LOCAL row lister.

    ``rows_by_name`` holds every row carrying a name (any generation,
    any status, any scope) — the shape
    ``SkillRepository.list_by_name`` returns for ONE scope.

    ``list_by_name_all_scopes`` is the CROSS-SCOPE lister (the shape
    ``SkillRepository.list_by_name_all_scopes`` returns): every row
    carrying the name, in EVERY scope. The head guard needs it to see
    the ``__system_default__`` scope rows.
    """

    def __init__(self, rows_by_name: dict[str, list[Any]] | None = None) -> None:
        self.rows_by_name = rows_by_name or {}
        self.variants: list[Any] = []

    def list_by_name(self, project_id, name):  # noqa: D102 — test double
        return [
            row
            for row in self.rows_by_name.get(name, [])
            if getattr(row, "project_id", None) == project_id
        ]

    def list_by_name_all_scopes(self, name):  # noqa: D102 — test double
        return list(self.rows_by_name.get(name, []))

    def get_by_name(self, project_id, name, generation=0):  # noqa: D102
        for row in self.rows_by_name.get(name, []):
            if (
                getattr(row, "project_id", None) == project_id
                and getattr(row, "generation", 0) == generation
            ):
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
        return {
            "injected": list(self.injected),
            "low_match": list(self.low_match),
        }


class FakeConfig:
    max_inject_skills = 2


def make_service(*, skill_repo: Any = None) -> SkillInjectionService:
    """Build a :class:`SkillInjectionService` over the doubles above."""
    return SkillInjectionService(
        search_service=FakeSearchService(),
        config=FakeConfig(),
        ab_test_repo=FakeAbTestRepo(),
        skill_repo=skill_repo if skill_repo is not None else FakeSkillRepo(),
    )


def make_file_skill(
    *,
    name: str = "bump-version",
    namespace: str = "ops",
    content: str = "# File canon\n",
    project_id: str = PROJECT,
    generation: int = 0,
) -> SimpleNamespace:
    """A stand-in for a :class:`ProjectFileSkill` (the file-canon shape)."""
    return SimpleNamespace(
        id=f"pf-{body_digest(content)[:16]}",
        address=f"pf:{namespace}:{name}",
        name=name,
        description="file-backed",
        content=content,
        namespace=namespace,
        project_id=project_id,
        body_path=f"{namespace}/skills/{name}/skill.md",
        root_path="/tmp/does-not-exist",
        status="active",
        is_active=True,
        generation=generation,
        ab_test_group=None,
        source="project-file",
        digest=body_digest(content),
        manifest={"version": "9.9.9"},
    )


class FakeFileSource:
    """Duck-typed ``ProjectSkillSourceService`` double.

    Resolves ONE file skill (by address or by bare name) and misses
    everything else.
    """

    def __init__(self, file_skill: Any = None) -> None:
        self.file_skill = file_skill
        self.lookups: list[str] = []

    async def resolve_active_project(
        self, instance_id=None, explicit_project_id=None
    ):  # noqa: D102 — test double
        return SimpleNamespace(
            project_id=explicit_project_id or PROJECT,
            roots=["/tmp/does-not-exist"],
            refused=False,
        )

    async def ensure_index(self, root, project_id):  # noqa: D102
        return None

    async def lookup_explicit(self, name_or_address, project_id):  # noqa: D102
        self.lookups.append(name_or_address)
        if self.file_skill is None:
            return None
        if name_or_address in (
            self.file_skill.address,
            self.file_skill.name,
        ):
            return self.file_skill
        return None


@pytest.fixture(autouse=True)
def _reset_counters():
    """Zero the guard's module-level counters around every test."""
    reset_head_mismatch_total()
    reset_stale_destructive_refusal_total()
    yield
    reset_head_mismatch_total()
    reset_stale_destructive_refusal_total()


# ============================================================
# The comparison base
# ============================================================


class TestScopeLocalHeadResolution:
    """The head is the SCOPE-LOCAL SERVABLE HEAD — never anything else."""

    def test_the_highest_servable_generation_in_scope_is_the_head(self):
        gen0 = make_skill(skill_id="row-0", generation=0)
        gen3 = make_skill(skill_id="row-3", generation=3)

        head = resolve_scope_local_servable_head(
            [gen0, gen3], project_id=PROJECT, name="lane-disk-sweep"
        )

        assert head is not None
        assert head.skill_id == "row-3"
        assert head.generation == 3
        assert head.project_id == PROJECT

    def test_the_resolution_is_independent_of_the_row_order(self):
        gen0 = make_skill(skill_id="row-0", generation=0)
        gen3 = make_skill(skill_id="row-3", generation=3)

        first = resolve_scope_local_servable_head(
            [gen0, gen3], project_id=PROJECT, name="lane-disk-sweep"
        )
        second = resolve_scope_local_servable_head(
            [gen3, gen0], project_id=PROJECT, name="lane-disk-sweep"
        )

        assert first is not None and second is not None
        assert first.skill_id == second.skill_id == "row-3"

    def test_servable_not_max_is_not_a_mismatch(self):
        """THE 6-FAMILY TRAP.

        The highest in-scope generation is NOT servable while a lower
        servable sibling is the one served. ``max(generation)`` would
        report this as a mismatch when it is CORRECT.
        """
        served = make_skill(skill_id="row-0", generation=0)
        non_servable_high = make_skill(
            skill_id="row-4",
            generation=4,
            is_active=False,
            status="inactive",
        )

        head = resolve_scope_local_servable_head(
            [served, non_servable_high],
            project_id=PROJECT,
            name="lane-disk-sweep",
        )

        assert head is not None
        assert head.skill_id == "row-0"
        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )
        assert report.outcome == OUTCOME_MATCH

    def test_cross_scope_immunity(self):
        """THE 94-FAMILY TRAP.

        Another project's higher generation must NOT become the head.
        ``skills.name`` is non-unique BY DESIGN — another project's
        row is that project's skill, never a newer revision of this
        one.
        """
        served = make_skill(skill_id="row-0", generation=0, project_id=PROJECT)
        foreign = make_skill(
            skill_id="foreign-9",
            generation=9,
            project_id=OTHER_PROJECT,
        )

        head = resolve_scope_local_servable_head(
            [served, foreign], project_id=PROJECT, name="lane-disk-sweep"
        )

        assert head is not None
        assert head.skill_id == "row-0"
        assert head.project_id == PROJECT
        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )
        assert report.outcome == OUTCOME_MATCH

    def test_a_foreign_row_is_never_elected_even_if_it_is_the_only_one(self):
        """The cross-scope check is DEFENSIVE as well as structural."""
        foreign = make_skill(
            skill_id="foreign-9", generation=9, project_id=OTHER_PROJECT
        )

        head = resolve_scope_local_servable_head(
            [foreign], project_id=PROJECT, name="lane-disk-sweep"
        )

        assert head is None

    def test_a_declared_disposition_row_is_never_elected_as_the_head(self):
        """A tooling artifact is not a skill body — it cannot be the reference."""
        artifact = make_skill(
            skill_id="artifact-1",
            generation=5,
            name="adversarial-plan-ledger-verification",
        )

        head = resolve_scope_local_servable_head(
            [artifact],
            project_id=PROJECT,
            name="adversarial-plan-ledger-verification",
        )

        assert head is None

    def test_no_servable_row_means_no_head(self):
        dead = make_skill(skill_id="row-0", is_active=False, status="inactive")

        head = resolve_scope_local_servable_head(
            [dead], project_id=PROJECT, name="lane-disk-sweep"
        )

        assert head is None


# ============================================================
# The comparison
# ============================================================


class TestTheComparison:
    """Generation AND body digest — the two mismatch shapes."""

    def test_a_mismatch_by_generation(self):
        served = make_skill(skill_id="row-0", generation=0)
        head = resolve_scope_local_servable_head(
            [served, make_skill(skill_id="row-3", generation=3)],
            project_id=PROJECT,
            name="lane-disk-sweep",
        )

        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )

        assert report.outcome == OUTCOME_MISMATCH
        assert report.mismatch_kind == MISMATCH_GENERATION
        assert report.generation_delta == 3
        assert report.head_skill_id == "row-3"
        assert report.head_project_id == PROJECT

    def test_a_mismatch_by_digest_at_an_identical_generation(self):
        """The backstop leg.

        The DB's unique constraint makes two rows at one generation
        impossible, so the leg is exercised on a hand-built head — it
        is the defense-in-depth that fires if the constraint ever
        changed.
        """
        served = make_skill(skill_id="row-0", content="# Served\n")
        head = make_head(
            skill_id="row-0b", content="# Head\n", generation=0
        )

        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )

        assert report.outcome == OUTCOME_MISMATCH
        assert report.mismatch_kind == MISMATCH_DIGEST
        assert report.generation_delta == 0
        assert report.digest_match is False

    def test_the_version_equal_but_body_different_shape(self):
        """THE SHAPE THE VERSION-ONLY GUARD IS BLIND TO.

        The two rows carry the SAME ``version:`` — so
        ``compare_versions("1.2.0", "1.2.0") >= 0`` and the
        pre-existing guard reasons "not_behind_head" and stays SILENT —
        while the body is a fraction of the head's. The digest leg and
        the generation leg see it.
        """
        served = make_skill(
            skill_id="row-0", content=versioned("# Served body\n", "1.2.0")
        )
        head = make_head(
            skill_id="row-1",
            content=versioned("# Head body\n", "1.2.0"),
            generation=1,
            version="1.2.0",
        )

        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )

        # The version channel says "not behind" — the guard must still see it.
        assert compare_versions("1.2.0", "1.2.0") >= 0
        assert report.served_version == "1.2.0"
        assert report.head_version == "1.2.0"
        assert report.outcome == OUTCOME_MISMATCH
        assert report.mismatch_kind == MISMATCH_GENERATION
        assert report.digest_match is False

    def test_head_unresolvable_is_not_a_mismatch(self):
        served = make_skill(skill_id="row-0")

        report = compare_served_to_head(
            served=served,
            head=None,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )

        assert report.outcome == OUTCOME_HEAD_UNRESOLVABLE
        assert report.mismatch_kind is None
        assert report.head_skill_id is None

    def test_an_unversioned_body_is_not_a_mismatch_by_itself(self):
        served = make_skill(skill_id="row-0", content="# No frontmatter\n")
        head = resolve_scope_local_servable_head(
            [served], project_id=PROJECT, name="lane-disk-sweep"
        )

        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )

        assert report.served_unversioned is True
        assert report.served_version is None
        assert report.outcome == OUTCOME_MATCH
        assert report.mismatch_kind is None

    def test_the_same_body_under_another_row_id_is_not_a_mismatch(self):
        served = make_skill(skill_id="row-0", content="# Same\n")
        head = make_head(skill_id="row-0b", content="# Same\n", generation=0)

        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )

        assert report.outcome == OUTCOME_BODY_IDENTICAL
        assert report.mismatch_kind is None

    def test_two_arms_of_one_a_b_group_are_not_a_mismatch(self):
        """A deliberate experiment allocation is never staleness."""
        served = make_skill(
            skill_id="arm-old", generation=1, ab_test_group="grp-1",
            content="# Old arm\n",
        )
        head = resolve_scope_local_servable_head(
            [
                served,
                make_skill(
                    skill_id="arm-new",
                    generation=2,
                    ab_test_group="grp-1",
                    content="# New arm\n",
                ),
            ],
            project_id=PROJECT,
            name="lane-disk-sweep",
        )

        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )

        assert report.ab_arm_allocation is True
        assert report.outcome == OUTCOME_AB_ARM_ALLOCATION
        assert report.mismatch_kind is None


# ============================================================
# The destructive registry — CLASS-LEVEL, not prose
# ============================================================


class TestTheDestructiveRegistry:
    """The class registry is the source of truth; the map is the piece
    it does not carry."""

    def test_the_class_registry_file_is_the_documented_source(self):
        """The registry this seam READS is the one the map names."""
        assert CLASS_REGISTRY_PATH.is_file()
        source = CLASS_REGISTRY_PATH.read_text(encoding="utf-8")
        assert "BUDGET_TABLE" in source
        assert "class_key" in source
        assert "executability" in source
        assert "EXECUTABLE_NOW" in source

    def test_the_registry_loads_and_reads_the_real_executabilities(self):
        registry = load_disk_class_registry()
        assert registry is not None
        assert registry["tmp-first-level-unattended"] == "executable-now"
        assert registry["superseded-release-stage-trees"] == "executable-now"
        assert registry["user-caches"] == "needs-one-time-step"

    def test_every_mapped_class_key_exists_in_the_registry(self):
        """Map ONLY to class keys that actually exist — never invent one."""
        registry = load_disk_class_registry()
        assert registry is not None
        mapped = set()
        for mapping in (
            DESTRUCTIVE_SKILL_CLASS_EXECUTES,
            DESTRUCTIVE_SKILL_CLASS_DELEGATING,
        ):
            for class_keys in mapping.values():
                mapped.update(class_keys)
        assert mapped, "the map must not be empty"
        for class_key in mapped:
            assert class_key in registry, (
                f"{class_key!r} is not a class in the class registry"
            )

    def test_the_skill_to_class_map(self):
        assert DESTRUCTIVE_SKILL_CLASS_EXECUTES["lane-disk-sweep"] == (
            "tmp-first-level-unattended",
        )
        assert DESTRUCTIVE_SKILL_CLASS_EXECUTES["worktree-reclaim"] == (
            "superseded-release-stage-trees",
        )
        assert DESTRUCTIVE_SKILL_CLASS_DELEGATING[
            "resource-threshold-response"
        ] == (
            "tmp-first-level-unattended",
            "superseded-release-stage-trees",
        )

    def test_the_executability_is_resolved_from_the_registry(self):
        assert (
            class_executability("tmp-first-level-unattended")
            == "executable-now"
        )
        assert (
            class_executability("superseded-release-stage-trees")
            == "executable-now"
        )

    def test_a_class_key_outside_the_registry_is_reported_not_invented(self):
        assert (
            class_executability("not-a-real-class")
            == EXECUTABILITY_NOT_IN_REGISTRY
        )

    def test_an_unreachable_registry_is_reported_as_unresolved_by_seam(
        self, monkeypatch
    ):
        monkeypatch.setattr(
            "daemon.services.skill_load_head_guard.load_disk_class_registry",
            lambda: None,
        )
        assert (
            class_executability("tmp-first-level-unattended")
            == EXECUTABILITY_UNRESOLVED_BY_SEAM
        )

    def test_the_unclassified_group_is_kept_and_disjoint(self):
        assert len(DESTRUCTIVE_CAPABILITY_UNCLASSIFIED) == 18
        assert "bounded-tmp-credential-sweep" in DESTRUCTIVE_CAPABILITY_UNCLASSIFIED
        assert "ab-partition-sweep-two-shot-signflip" in (
            DESTRUCTIVE_CAPABILITY_UNCLASSIFIED
        )
        assert DESTRUCTIVE_CAPABILITY_UNCLASSIFIED.isdisjoint(
            DESTRUCTIVE_SKILL_CLASS_EXECUTES
        )
        assert DESTRUCTIVE_CAPABILITY_UNCLASSIFIED.isdisjoint(
            DESTRUCTIVE_SKILL_CLASS_DELEGATING
        )

    def test_the_unknown_with_idioms_group(self):
        assert DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS == frozenset(
            {"install-opendesign"}
        )
        assert (
            classify_destructive_capability("install-opendesign")
            == DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS
        )
        # It maps to NO class — a class is never invented for it.
        assert destructive_class_keys("install-opendesign") == ()

    def test_the_classification_of_every_group(self):
        assert (
            classify_destructive_capability("lane-disk-sweep")
            == DESTRUCTIVE_CLASSIFICATION_EXECUTES
        )
        assert (
            classify_destructive_capability("worktree-reclaim")
            == DESTRUCTIVE_CLASSIFICATION_EXECUTES
        )
        assert (
            classify_destructive_capability("resource-threshold-response")
            == DESTRUCTIVE_CLASSIFICATION_DELEGATING
        )
        assert (
            classify_destructive_capability("post-fold-residue-sweep")
            == DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED
        )
        assert classify_destructive_capability("some-benign-skill") is None

    def test_the_marker_spec_is_a_checked_in_file(self):
        """④(b) — the marker strings live in ONE checked-in file."""
        assert MARKER_SPEC_PATH.is_file()
        payload = json.loads(MARKER_SPEC_PATH.read_text(encoding="utf-8"))
        assert set(payload["skills"]) == {
            "lane-disk-sweep",
            "worktree-reclaim",
            "resource-threshold-response",
        }

    def test_the_daemon_module_holds_no_second_copy_of_the_markers(self):
        """The guard module must NOT carry the marker strings."""
        source = Path(
            inspect.getfile(
                __import__(
                    "daemon.services.skill_load_head_guard",
                    fromlist=["skill_load_head_guard"],
                )
            )
        ).read_text(encoding="utf-8")

        assert "DESTRUCTIVE_PROTECTION_MARKERS" not in source
        assert "REFUSED_REGISTERED_WORKTREE" not in source
        assert "kind=worktree-reclaim" not in source

    def test_the_marker_spec_is_read_at_runtime(self):
        spec = load_protection_markers()
        assert spec is not None
        assert spec["lane-disk-sweep"]
        assert spec["worktree-reclaim"]
        assert spec["resource-threshold-response"]

    def test_every_marker_is_present_in_its_canonical_body(self):
        """Criterion 5 — the marker strings are UNCHANGED and each one
        is present in the canonical body the spec names."""
        payload = json.loads(MARKER_SPEC_PATH.read_text(encoding="utf-8"))
        repo_root = Path(__file__).resolve().parents[3]
        for skill, markers in payload["skills"].items():
            body_path = repo_root / payload["source_of_truth"][skill]
            assert body_path.is_file(), body_path
            body = body_path.read_text(encoding="utf-8")
            for marker in markers:
                assert marker in body, f"{skill}: {marker!r} is missing"

    def test_the_missing_protection_markers_are_named(self):
        body = "# Body with no fence vocabulary at all\n"
        missing = missing_protection_markers("lane-disk-sweep", body)

        assert "MANDATORY COLUMN" in missing
        assert "THE SECOND READER" in missing
        assert "<!-- BEGIN ADDED 2026-12-21 (STAGE-TREE-24H-RETENTION)" in missing

    def test_a_body_carrying_every_marker_reports_none_missing(self):
        spec = load_protection_markers()
        assert spec is not None
        body = "\n".join(spec["lane-disk-sweep"]) + "\n"

        assert missing_protection_markers("lane-disk-sweep", body) == ()

    def test_an_unclassified_family_has_no_protection_markers(self):
        assert (
            missing_protection_markers("post-fold-residue-sweep", "# Body\n")
            == ()
        )

    def test_the_marker_status_is_resolved_for_a_destructive_family(self):
        assert (
            protection_markers_status("lane-disk-sweep")
            == PROTECTION_MARKERS_STATUS_RESOLVED
        )

    def test_an_unreachable_marker_spec_is_reported_as_unresolved(self, monkeypatch):
        """Never a guess, never an invented count."""
        monkeypatch.setattr(
            "daemon.services.skill_load_head_guard.load_protection_markers",
            lambda: None,
        )
        assert (
            missing_protection_markers("lane-disk-sweep", "# Body\n")
            == (PROTECTION_MARKERS_UNRESOLVED_BY_SEAM,)
        )
        assert (
            protection_markers_status("lane-disk-sweep")
            == PROTECTION_MARKERS_STATUS_UNRESOLVED
        )

    def test_the_registry_comment_carries_the_68_percent_fact(self):
        """The registry's comment MUST state the coverage gap.

        462 of 676 bodies have no destructiveness classification at
        all — that is WHY warn is the default and refuse is the
        exception. The fact is pinned in CODE (a source assertion), not
        only in the prose.
        """
        source = Path(
            inspect.getfile(
                __import__(
                    "daemon.services.skill_load_head_guard",
                    fromlist=["skill_load_head_guard"],
                )
            )
        ).read_text(encoding="utf-8")

        assert "462 of 676" in source
        assert "68%" in source

    def test_the_counter_evidence_comment_is_pinned(self):
        """The regex-only false positives that make a name match NOT a
        classification are recorded in the registry's comment."""
        source = Path(
            inspect.getfile(
                __import__(
                    "daemon.services.skill_load_head_guard",
                    fromlist=["skill_load_head_guard"],
                )
            )
        ).read_text(encoding="utf-8")

        assert "code-refactor" in source
        assert "health-check" in source
        assert "opendesign.generate-pipeline" in source
        assert "FALSE POSITIVES" in source


# ============================================================
# The seam entry point
# ================================================================


class TestCheckExplicitLoadHead:
    """The orchestrator — WARN MODE, never raises, never refuses."""

    @pytest.mark.asyncio
    async def test_a_provider_failure_degrades_to_an_error_outcome(self):
        async def exploding(name, project_id):
            raise RuntimeError("the row lookup exploded")

        report = await check_explicit_load_head(
            served=make_skill(),
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=exploding,
        )

        assert report.outcome == OUTCOME_ERROR
        assert report.mismatch_kind is None

    @pytest.mark.asyncio
    async def test_a_mismatch_is_reported_with_a_stable_event(self, caplog):
        served = make_skill(skill_id="row-0", generation=0)

        async def provider(name, project_id):
            return [
                served,
                make_skill(skill_id="row-3", generation=3),
            ]

        with caplog.at_level(logging.WARNING):
            report = await check_explicit_load_head(
                served=served,
                skill_name="lane-disk-sweep",
                project_id=PROJECT,
                load_class=LOAD_CLASS_DB_ROW,
                rows_provider=provider,
            )

        assert report.outcome == OUTCOME_MISMATCH
        assert report.mismatch_kind == MISMATCH_GENERATION
        assert report.head_project_id == PROJECT
        events = [
            getattr(record, "event", None) for record in caplog.records
        ]
        assert "skill_explicit_load_head_mismatch" in events
        # The refusal has its OWN event — it is a distinct verdict.
        assert (
            "skill_explicit_load_stale_destructive_refused" in events
        )
        assert get_head_mismatch_total() == 1
        assert get_stale_destructive_refusal_total() == 1

    @pytest.mark.asyncio
    async def test_the_bare_family_key_is_used_for_a_pf_address(self):
        """A ``pf:<ns>:<name>`` address names a FILE canon; the DB family
        key is the BARE name — the namespace is a path component."""
        assert bare_skill_name("pf:ops:bump-version") == "bump-version"
        assert bare_skill_name("lane-disk-sweep") == "lane-disk-sweep"

        seen: list[tuple[str, Any]] = []

        async def provider(name, project_id):
            seen.append((name, project_id))
            return []

        await check_explicit_load_head(
            served=make_file_skill(),
            skill_name="pf:ops:bump-version",
            project_id=PROJECT,
            load_class=LOAD_CLASS_PF_FILE_CANON,
            rows_provider=provider,
        )

        assert seen == [("bump-version", PROJECT)]

    @pytest.mark.asyncio
    async def test_the_scope_comes_from_the_served_body(self):
        seen: list[tuple[str, Any]] = []

        async def provider(name, project_id):
            seen.append((name, project_id))
            return []

        await check_explicit_load_head(
            served=make_file_skill(project_id=OTHER_PROJECT),
            skill_name="pf:ops:bump-version",
            project_id=PROJECT,
            load_class=LOAD_CLASS_PF_FILE_CANON,
            rows_provider=provider,
        )

        assert seen == [("bump-version", OTHER_PROJECT)]


# ============================================================
# Placement — the guard is reached from EVERY explicit-load class
# ================================================================


class TestPlacement:
    """THE PLACEMENT TRAP.

    ``inject_explicit_skill`` produces a body in THREE ways, and TWO
    of them RETURN BEFORE the DB resolution. A guard placed after them
    would never see those classes, and its receipt would read as
    complete while two thirds of the explicit-load surface was
    unguarded.
    """

    @pytest.fixture
    def spy(self, monkeypatch):
        """Record every guard call the injection service makes."""
        calls: list[dict[str, Any]] = []

        async def fake_check(**kwargs):
            calls.append(kwargs)
            return HeadGuardReport(
                outcome=OUTCOME_MATCH,
                skill_name=kwargs.get("skill_name", ""),
                load_class=kwargs.get("load_class", ""),
            )

        monkeypatch.setattr(
            injection_module, "check_explicit_load_head", fake_check
        )
        return calls

    @pytest.mark.asyncio
    async def test_the_db_row_class_reaches_the_guard(self, spy):
        served = make_skill(skill_id="row-0", generation=0)
        repo = FakeSkillRepo({"lane-disk-sweep": [served]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert text and "lane-disk-sweep" in text
        assert ids == ["row-0"]
        assert len(spy) == 1
        assert spy[0]["load_class"] == LOAD_CLASS_DB_ROW

    @pytest.mark.asyncio
    async def test_the_pf_file_canon_class_reaches_the_guard(self, spy):
        file_skill = make_file_skill(name="bump-version", namespace="ops")
        repo = FakeSkillRepo({})
        service = make_service(skill_repo=repo)
        service.set_file_source(FakeFileSource(file_skill))

        text, ids = await service.inject_explicit_skill(
            skill_name="pf:ops:bump-version",
            project_id=PROJECT,
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert text and "File canon" in text
        assert ids == [file_skill.id]
        assert len(spy) == 1
        assert spy[0]["load_class"] == LOAD_CLASS_PF_FILE_CANON

    @pytest.mark.asyncio
    async def test_the_bare_name_file_source_class_reaches_the_guard(self, spy):
        file_skill = make_file_skill(name="bump-version", namespace="ops")
        repo = FakeSkillRepo({})
        service = make_service(skill_repo=repo)
        service.set_file_source(FakeFileSource(file_skill))

        text, ids = await service.inject_explicit_skill(
            skill_name="bump-version",
            project_id=PROJECT,
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert text and "File canon" in text
        assert ids == [file_skill.id]
        assert len(spy) == 1
        assert spy[0]["load_class"] == LOAD_CLASS_FILE_SOURCE

    @pytest.mark.asyncio
    async def test_a_guard_failure_does_not_break_the_load(self, monkeypatch):
        async def exploding(**kwargs):
            raise RuntimeError("the guard exploded")

        monkeypatch.setattr(
            injection_module, "check_explicit_load_head", exploding
        )
        served = make_skill(skill_id="row-0", generation=0)
        repo = FakeSkillRepo({"lane-disk-sweep": [served]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert text and "lane-disk-sweep" in text
        assert ids == ["row-0"]


# ================================================================
# Warn mode — the guard refuses to refuse
# ================================================================


class TestWarnMode:
    """WARN by default; the ONE refusal is the destructive registry."""

    @pytest.mark.asyncio
    async def test_the_stale_destructive_body_is_refused(self):
        """D1 — a stale body of a skill in the EXECUTES registry is
        REFUSED with the typed token instead of being injected."""
        served = make_skill(
            skill_id="row-0", generation=0, content="# The stale body\n"
        )
        evolved = make_skill(
            skill_id="row-3", generation=3, content="# The evolved body\n"
        )
        repo = FakeSkillRepo({"lane-disk-sweep": [served, evolved]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        # The stale body is NOT injected — the refusal envelope is.
        assert text and SKILL_STALE_DESTRUCTIVE_HEAD in text
        assert "# The stale body" not in text
        assert "# The evolved body" not in text
        assert ids == []
        assert get_head_mismatch_total() == 1
        assert get_stale_destructive_refusal_total() == 1

    @pytest.mark.asyncio
    async def test_the_stale_non_destructive_body_is_still_served(self):
        """The WARN default is untouched: a stale body OUTSIDE the
        destructive registry is reported and still served."""
        served = make_skill(
            skill_id="row-0",
            name="bump-version",
            generation=0,
            content="# The stale body\n",
        )
        evolved = make_skill(
            skill_id="row-3",
            name="bump-version",
            generation=3,
            content="# The evolved body\n",
        )
        repo = FakeSkillRepo({"bump-version": [served, evolved]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="bump-version",
            project_id=PROJECT,
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert text and "The stale body" in text
        assert "The evolved body" not in text
        assert ids == ["row-0"]
        assert get_head_mismatch_total() == 1
        assert get_stale_destructive_refusal_total() == 0

    @pytest.mark.asyncio
    async def test_the_mismatch_line_names_every_required_field(self, caplog):
        served = make_skill(
            skill_id="row-0",
            generation=0,
            content=versioned("# The stale body\n", "1.1.0"),
        )
        evolved = make_skill(
            skill_id="row-3",
            generation=3,
            content=versioned("# The evolved body\n", "1.2.0"),
        )
        repo = FakeSkillRepo({"lane-disk-sweep": [served, evolved]})
        service = make_service(skill_repo=repo)

        with caplog.at_level(logging.WARNING):
            await service.inject_explicit_skill(
                skill_name="lane-disk-sweep",
                project_id=PROJECT,
                instance_id="i",
                message_id="m",
                agent_id="worker",
            )

        records = [
            record
            for record in caplog.records
            if getattr(record, "event", None)
            == "skill_explicit_load_head_mismatch"
        ]
        assert records, "the mismatch must produce one operator-visible line"
        message = records[0].getMessage()
        # skill name; served row id + version; head row id + version;
        # generation delta; digest match/differ; head scope.
        assert "lane-disk-sweep" in message
        assert "row-0" in message
        assert "1.1.0" in message
        assert "row-3" in message
        assert "1.2.0" in message
        assert PROJECT in message
        assert "digest_match=False" in message

    @pytest.mark.asyncio
    async def test_the_mismatch_line_names_the_class_key_and_executability(
        self, caplog
    ):
        served = make_skill(
            skill_id="row-0", generation=0, content="# The stale body\n"
        )
        evolved = make_skill(
            skill_id="row-3", generation=3, content="# The evolved body\n"
        )
        repo = FakeSkillRepo({"lane-disk-sweep": [served, evolved]})
        service = make_service(skill_repo=repo)

        with caplog.at_level(logging.WARNING):
            await service.inject_explicit_skill(
                skill_name="lane-disk-sweep",
                project_id=PROJECT,
                instance_id="i",
                message_id="m",
                agent_id="worker",
            )

        records = [
            record
            for record in caplog.records
            if getattr(record, "event", None)
            == "skill_explicit_load_head_mismatch"
        ]
        assert records
        message = records[0].getMessage()
        assert "class_keys=tmp-first-level-unattended" in message
        assert "executabilities=executable-now" in message
        assert "destructive=executes" in message

    @pytest.mark.asyncio
    async def test_a_destructive_mismatch_names_the_missing_markers(self, caplog):
        served = make_skill(
            skill_id="row-0",
            name="lane-disk-sweep",
            generation=0,
            content="# A body that lost its fence vocabulary\n",
        )
        evolved = make_skill(
            skill_id="row-3",
            name="lane-disk-sweep",
            generation=3,
            content="# A newer body\n",
        )
        repo = FakeSkillRepo({"lane-disk-sweep": [served, evolved]})
        service = make_service(skill_repo=repo)

        with caplog.at_level(logging.WARNING):
            await service.inject_explicit_skill(
                skill_name="lane-disk-sweep",
                project_id=PROJECT,
                instance_id="i",
                message_id="m",
                agent_id="worker",
            )

        records = [
            record
            for record in caplog.records
            if getattr(record, "event", None)
            == "skill_explicit_load_head_mismatch"
        ]
        assert records
        message = records[0].getMessage()
        assert "destructive=executes" in message
        assert "MANDATORY COLUMN" in message

    @pytest.mark.asyncio
    async def test_an_unclassified_destructive_family_is_reported_distinctly(
        self, caplog
    ):
        served = make_skill(
            skill_id="row-0",
            name="post-fold-residue-sweep",
            generation=0,
            content="# A body\n",
        )
        evolved = make_skill(
            skill_id="row-3",
            name="post-fold-residue-sweep",
            generation=3,
            content="# A newer body\n",
        )
        repo = FakeSkillRepo({"post-fold-residue-sweep": [served, evolved]})
        service = make_service(skill_repo=repo)

        with caplog.at_level(logging.WARNING):
            text, ids = await service.inject_explicit_skill(
                skill_name="post-fold-residue-sweep",
                project_id=PROJECT,
                instance_id="i",
                message_id="m",
                agent_id="worker",
            )

        events = [
            getattr(record, "event", None) for record in caplog.records
        ]
        assert "skill_explicit_load_destructive_unclassified" in events
        # It is REPORTED — never refused: the body is still served.
        assert text and "A body" in text
        assert ids == ["row-0"]

    @pytest.mark.asyncio
    async def test_an_unknown_with_idioms_family_is_reported_distinctly(
        self, caplog
    ):
        served = make_skill(
            skill_id="row-0",
            name="install-opendesign",
            generation=0,
            content="# A body\n",
        )
        evolved = make_skill(
            skill_id="row-3",
            name="install-opendesign",
            generation=3,
            content="# A newer body\n",
        )
        repo = FakeSkillRepo({"install-opendesign": [served, evolved]})
        service = make_service(skill_repo=repo)

        with caplog.at_level(logging.WARNING):
            text, ids = await service.inject_explicit_skill(
                skill_name="install-opendesign",
                project_id=PROJECT,
                instance_id="i",
                message_id="m",
                agent_id="worker",
            )

        events = [
            getattr(record, "event", None) for record in caplog.records
        ]
        assert (
            "skill_explicit_load_destructive_unknown_with_idioms" in events
        )
        assert text and "A body" in text
        assert ids == ["row-0"]


# ============================================================
# The three-class scope rule (⑥)
# ============================================================


class TestTheThreeClassScopeRule:
    """⑥ — the head's scope is CLASSIFIED, and ``__system_default__``
    is a LEGITIMATE head scope."""

    def test_a_system_default_row_can_be_elected_as_the_head(self):
        """THE DEFECT: the ``__system_default__`` scope holds the real
        head of a name. It must be electable — not skipped."""
        served = make_skill(skill_id="ccc2e378", generation=0, project_id=PROJECT)
        head_row = make_skill(
            skill_id="2f735f66",
            generation=10,
            project_id=SYSTEM_DEFAULT,
        )

        head = resolve_scope_local_servable_head(
            [served, head_row], project_id=PROJECT, name="lane-disk-sweep"
        )

        assert head is not None
        assert head.skill_id == "2f735f66"
        assert head.generation == 10
        assert head.project_id == SYSTEM_DEFAULT
        assert head.scope_class == HEAD_SCOPE_SYSTEM_DEFAULT

    def test_the_live_shape_is_a_reported_mismatch_not_head_unresolvable(self):
        """AC3 — ``lane-disk-sweep@83da04de`` served ``ccc2e378``
        (generation 0) against the ``__system_default__`` head
        ``2f735f66`` (generation 10) is a REPORTED mismatch."""
        served = make_skill(
            skill_id="ccc2e378",
            generation=0,
            project_id=PROJECT,
            content=versioned("# Served\n", "1.2.0"),
        )
        head_row = make_skill(
            skill_id="2f735f66",
            generation=10,
            project_id=SYSTEM_DEFAULT,
            content=versioned("# Head\n", "1.12.0"),
        )

        resolution = resolve_head_with_scope_class(
            [served, head_row], project_id=PROJECT, name="lane-disk-sweep"
        )
        assert resolution.scope_class == HEAD_SCOPE_SYSTEM_DEFAULT

        report = compare_served_to_head(
            served=served,
            head=resolution.head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            scope_class=resolution.scope_class,
        )

        assert report.outcome == OUTCOME_MISMATCH
        assert report.mismatch_kind == MISMATCH_GENERATION
        assert report.head_scope_class == HEAD_SCOPE_SYSTEM_DEFAULT
        assert report.head_project_id == SYSTEM_DEFAULT

    def test_every_mismatch_report_carries_the_head_scope_class(self):
        served = make_skill(skill_id="row-0", generation=0)
        head = resolve_scope_local_servable_head(
            [served, make_skill(skill_id="row-3", generation=3)],
            project_id=PROJECT,
            name="lane-disk-sweep",
        )

        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
        )

        assert report.outcome == OUTCOME_MISMATCH
        assert report.head_scope_class == HEAD_SCOPE_SAME_SCOPE

    def test_an_other_project_row_is_never_elected_as_the_head(self):
        """A non-``__system_default__`` other project must NEVER be the
        reference body."""
        foreign = make_skill(
            skill_id="foreign-9", generation=9, project_id=OTHER_PROJECT
        )

        resolution = resolve_head_with_scope_class(
            [foreign], project_id=PROJECT, name="lane-disk-sweep"
        )

        assert resolution.head is None
        assert resolution.scope_class == HEAD_SCOPE_OTHER_PROJECT
        assert resolution.cross_scope_row_ids == ("foreign-9",)

    @pytest.mark.asyncio
    async def test_the_cross_scope_break_is_flagged_distinctly(self, caplog):
        """Its own reason token and its own log event — never silently
        dropped, never a version comparison."""
        served = make_skill(skill_id="row-0", generation=0)
        foreign = make_skill(
            skill_id="foreign-9", generation=9, project_id=OTHER_PROJECT
        )

        async def provider(name, project_id):
            return [served, foreign]

        with caplog.at_level(logging.WARNING):
            report = await check_explicit_load_head(
                served=served,
                skill_name="lane-disk-sweep",
                project_id=PROJECT,
                load_class=LOAD_CLASS_DB_ROW,
                rows_provider=provider,
            )

        assert report.head_scope_class == HEAD_SCOPE_OTHER_PROJECT
        assert report.cross_scope_row_ids == ("foreign-9",)
        events = [getattr(r, "event", None) for r in caplog.records]
        assert "skill_explicit_load_cross_scope_isolation" in events
        isolation = [
            r
            for r in caplog.records
            if getattr(r, "event", None)
            == "skill_explicit_load_cross_scope_isolation"
        ]
        assert isolation
        assert REASON_CROSS_SCOPE_ISOLATION in isolation[0].getMessage()

    def test_a_same_generation_copy_in_another_project_is_not_a_break(self):
        """``skills.name`` is NON-UNIQUE by design — another project's
        generation-0 clone is that project's copy, not a break."""
        served = make_skill(skill_id="row-0", generation=0)
        foreign = make_skill(
            skill_id="foreign-0", generation=0, project_id=OTHER_PROJECT
        )

        resolution = resolve_head_with_scope_class(
            [served, foreign], project_id=PROJECT, name="lane-disk-sweep"
        )

        assert resolution.head is not None
        assert resolution.head.skill_id == "row-0"
        assert resolution.scope_class == HEAD_SCOPE_SAME_SCOPE
        assert resolution.cross_scope_row_ids == ()

    def test_the_caller_scope_wins_when_both_scopes_hold_rows(self):
        """The highest generation across the LEGITIMATE scopes is the
        head; the caller's own row is never displaced by a lower one."""
        served = make_skill(skill_id="row-5", generation=5, project_id=PROJECT)
        system_row = make_skill(
            skill_id="sys-3", generation=3, project_id=SYSTEM_DEFAULT
        )

        head = resolve_scope_local_servable_head(
            [served, system_row], project_id=PROJECT, name="lane-disk-sweep"
        )

        assert head is not None
        assert head.skill_id == "row-5"
        assert head.scope_class == HEAD_SCOPE_SAME_SCOPE

    def test_the_system_default_id_comes_from_the_repo_constants(self):
        """Not a fresh literal: the repo's own constant resolves to the
        same id the repo names elsewhere."""
        assert SYSTEM_DEFAULT == "71931ae0-0f25-5fbf-853b-2a78cc978d7e"

    def test_a_cross_scope_only_family_is_its_own_outcome(self):
        foreign = make_skill(
            skill_id="foreign-9", generation=9, project_id=OTHER_PROJECT
        )
        resolution = resolve_head_with_scope_class(
            [foreign], project_id=PROJECT, name="lane-disk-sweep"
        )
        report = compare_served_to_head(
            served=make_skill(skill_id="row-0", generation=0),
            head=resolution.head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            scope_class=resolution.scope_class,
            cross_scope_row_ids=resolution.cross_scope_row_ids,
        )

        assert report.outcome == OUTCOME_CROSS_SCOPE_ISOLATION
        assert report.mismatch_kind is None
        assert report.head_scope_class == HEAD_SCOPE_OTHER_PROJECT


# ============================================================
# The typed refusal (D1)
# ============================================================


class TestTheTypedRefusal:
    """D1 — the refusal set is the EXPLICIT registry in code, and
    nothing else."""

    def test_the_executes_registry_refuses(self):
        assert "lane-disk-sweep" in DESTRUCTIVE_SKILL_CLASS_EXECUTES
        assert "worktree-reclaim" in DESTRUCTIVE_SKILL_CLASS_EXECUTES

    def test_the_delegating_registry_refuses(self):
        assert "resource-threshold-response" in (
            DESTRUCTIVE_SKILL_CLASS_DELEGATING
        )

    def test_a_stale_executes_body_carries_the_typed_token(self):
        served = make_skill(
            skill_id="ccc2e378", generation=0, project_id=PROJECT
        )
        head_row = make_skill(
            skill_id="2f735f66", generation=10, project_id=SYSTEM_DEFAULT
        )
        resolution = resolve_head_with_scope_class(
            [served, head_row], project_id=PROJECT, name="lane-disk-sweep"
        )

        report = compare_served_to_head(
            served=served,
            head=resolution.head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            scope_class=resolution.scope_class,
        )

        assert report.outcome == OUTCOME_MISMATCH
        assert report.refusal == SKILL_STALE_DESTRUCTIVE_HEAD

    def test_a_stale_delegating_body_carries_the_typed_token(self):
        served = make_skill(
            skill_id="row-0",
            name="resource-threshold-response",
            generation=0,
        )
        head_row = make_skill(
            skill_id="row-3",
            name="resource-threshold-response",
            generation=3,
        )
        resolution = resolve_head_with_scope_class(
            [served, head_row],
            project_id=PROJECT,
            name="resource-threshold-response",
        )

        report = compare_served_to_head(
            served=served,
            head=resolution.head,
            skill_name="resource-threshold-response",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            scope_class=resolution.scope_class,
        )

        assert report.refusal == SKILL_STALE_DESTRUCTIVE_HEAD

    def test_a_non_destructive_stale_body_carries_no_token(self):
        served = make_skill(
            skill_id="row-0", name="bump-version", generation=0
        )
        head_row = make_skill(
            skill_id="row-3", name="bump-version", generation=3
        )
        resolution = resolve_head_with_scope_class(
            [served, head_row], project_id=PROJECT, name="bump-version"
        )

        report = compare_served_to_head(
            served=served,
            head=resolution.head,
            skill_name="bump-version",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            scope_class=resolution.scope_class,
        )

        assert report.outcome == OUTCOME_MISMATCH
        assert report.refusal is None

    def test_an_unclassified_family_is_never_refused(self):
        served = make_skill(
            skill_id="row-0", name="post-fold-residue-sweep", generation=0
        )
        head_row = make_skill(
            skill_id="row-3", name="post-fold-residue-sweep", generation=3
        )
        resolution = resolve_head_with_scope_class(
            [served, head_row],
            project_id=PROJECT,
            name="post-fold-residue-sweep",
        )

        report = compare_served_to_head(
            served=served,
            head=resolution.head,
            skill_name="post-fold-residue-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            scope_class=resolution.scope_class,
        )

        assert report.outcome == OUTCOME_MISMATCH
        assert report.refusal is None

    def test_an_ab_arm_allocation_is_never_refused(self):
        served = make_skill(
            skill_id="arm-old",
            name="lane-disk-sweep",
            generation=1,
            ab_test_group="grp-1",
        )
        head_row = make_skill(
            skill_id="arm-new",
            name="lane-disk-sweep",
            generation=2,
            ab_test_group="grp-1",
        )
        resolution = resolve_head_with_scope_class(
            [served, head_row], project_id=PROJECT, name="lane-disk-sweep"
        )

        report = compare_served_to_head(
            served=served,
            head=resolution.head,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            scope_class=resolution.scope_class,
        )

        assert report.outcome == OUTCOME_AB_ARM_ALLOCATION
        assert report.refusal is None

    @pytest.mark.asyncio
    async def test_the_refusal_is_observable_and_counted(self, caplog):
        served = make_skill(
            skill_id="row-0", generation=0, content="# The stale body\n"
        )
        evolved = make_skill(
            skill_id="row-3", generation=3, content="# The evolved body\n"
        )
        repo = FakeSkillRepo({"lane-disk-sweep": [served, evolved]})
        service = make_service(skill_repo=repo)

        with caplog.at_level(logging.WARNING):
            text, ids = await service.inject_explicit_skill(
                skill_name="lane-disk-sweep",
                project_id=PROJECT,
                instance_id="i",
                message_id="m",
                agent_id="worker",
            )

        assert text and SKILL_STALE_DESTRUCTIVE_HEAD in text
        assert ids == []
        assert get_stale_destructive_refusal_total() == 1
        events = [getattr(r, "event", None) for r in caplog.records]
        assert "skill_explicit_load_stale_destructive_refused" in events

    @pytest.mark.asyncio
    async def test_the_refusal_reaches_the_caller_not_a_silent_miss(self):
        """The caller SEES the refusal — it is not a silent no-body."""
        served = make_skill(skill_id="row-0", generation=0)
        evolved = make_skill(skill_id="row-3", generation=3)
        repo = FakeSkillRepo({"lane-disk-sweep": [served, evolved]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert text is not None
        assert "ERROR: skill load refused" in text
        assert SKILL_STALE_DESTRUCTIVE_HEAD in text

    @pytest.mark.asyncio
    async def test_a_guard_failure_still_degrades_to_a_served_body(self, monkeypatch):
        """FAIL-SOFT — an internal failure never raises into the load
        path and never blocks the load."""
        async def exploding(**kwargs):
            raise RuntimeError("the guard exploded")

        monkeypatch.setattr(
            injection_module, "check_explicit_load_head", exploding
        )
        served = make_skill(skill_id="row-0", generation=0)
        evolved = make_skill(skill_id="row-3", generation=3)
        repo = FakeSkillRepo({"lane-disk-sweep": [served, evolved]})
        service = make_service(skill_repo=repo)

        text, ids = await service.inject_explicit_skill(
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            instance_id="i",
            message_id="m",
            agent_id="worker",
        )

        assert text and "lane-disk-sweep" in text
        assert ids == ["row-0"]


# ============================================================
# AST HELPERS — the shared-resolver CALL is asserted over CODE
# ================================================================
#
# WHY THIS EXISTS (round 2, C2): the two nodes in the class below
# used to assert that the auto-load seam reaches the shared head
# ELECTION over RAW SOURCE TEXT — ``"resolve_for_serving" in
# inspect.getsource(context_messages._head_preferred_auto_load_row)``
# — and that substring is SATISFIABLE BY THE DOCSTRING ALONE (and, at
# module level, BY THE IMPORT ALONE).  The reviewer MEASURED it: with
# the ``resolve_for_serving(...)`` CALL removed from
# ``_head_preferred_auto_load_row`` (docstring + module import KEPT),
# every node of that class stayed GREEN — the restated invariant was
# NOT enforced.
#
# The fix asserts the CALL over CODE: the module is PARSED and the
# auto-load function's AST is walked.  A parsed AST carries NO
# comments, and a docstring is a string CONSTANT (never a NAME), so
# neither can satisfy a name-shaped assertion; only a real call site
# can.
#
# THE CALL SHAPE THAT IS ACTUALLY SHIPPED: the auto-load seam invokes
# the resolver THROUGH ``asyncio.to_thread`` —
# ``await asyncio.to_thread(resolve_for_serving, name, ...)`` — so the
# resolver is the CALLABLE PASSED TO a call, NOT the callee itself.
# BOTH shapes count as "the resolver is called" (see
# ``_calls_the_shared_resolver``); a callee-only check would fail
# against the shipped tree.

#: The auto-load seam's adapter — the ONE function that must CALL the
#: shared resolver.
AUTO_LOAD_SEAM_FUNCTION = "_head_preferred_auto_load_row"

#: The shared resolver's canonical name in ``skill_head_selection``.
SHARED_RESOLVER_NAME = "resolve_for_serving"

#: The module that owns the shared head ELECTION.
SHARED_ELECTION_MODULE = "skill_head_selection"


def _module_ast(module: Any) -> ast.Module:
    """The PARSED source of an imported module.

    ``inspect.getsource`` returns the module's text; parsing it drops
    the comments and turns every docstring into a string CONSTANT —
    so a NAME-shaped assertion over the tree can only be satisfied by
    CODE.
    """
    return ast.parse(inspect.getsource(module))


def _resolver_symbols(tree: ast.Module) -> tuple[set[str], set[str]]:
    """The LOCAL symbols under which the shared resolver is reachable.

    Returns ``(direct_names, module_names)``:

    * ``direct_names`` — the local name(s) bound by
      ``from ... import resolve_for_serving [as alias]``;
    * ``module_names`` — the local name(s) of an imported MODULE that
      carries the resolver as an attribute (the
      ``selection.resolve_for_serving(...)`` shape).

    Both are read off the IMPORT statements — never off prose.
    """
    direct: set[str] = set()
    modules: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        for alias in node.names:
            if alias.name == SHARED_RESOLVER_NAME:
                direct.add(alias.asname or alias.name)
            elif alias.name == SHARED_ELECTION_MODULE:
                modules.add(alias.asname or alias.name)
    return direct, modules


def _calls_the_shared_resolver(
    func: ast.AST,
    direct: set[str],
    modules: set[str],
) -> bool:
    """True when ``func``'s subtree CALLS the shared resolver.

    TWO call shapes count — both are "the resolver is called":

    * the resolver IS the callee (``resolve_for_serving(...)``);
    * the resolver is PASSED AS THE CALLABLE (``asyncio.to_thread(
      resolve_for_serving, ...)`` — the shape the auto-load seam
      actually ships).

    A bare NAME reference that is never called (a dead assignment, an
    unused import) does NOT count: the walk only inspects ``ast.Call``
    nodes.
    """
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        callee = node.func
        if isinstance(callee, ast.Name) and callee.id in direct:
            return True
        if (
            isinstance(callee, ast.Attribute)
            and callee.attr == SHARED_RESOLVER_NAME
            and isinstance(callee.value, ast.Name)
            and callee.value.id in modules
        ):
            return True
        for arg in list(node.args) + [kw.value for kw in node.keywords]:
            if isinstance(arg, ast.Name) and arg.id in direct:
                return True
    return False


def _auto_load_seam_calls_the_shared_resolver(module: Any) -> bool:
    """THE CODE-LEVEL PROOF: the auto-load seam CALLS the shared resolver.

    Reads the PARSED module, resolves the symbol the shared resolver is
    imported as, finds the auto-load seam's function and asks the
    function's AST whether it calls that symbol.  The module-level
    IMPORT and the seam's DOCSTRING are NOT call sites, so neither can
    satisfy this.
    """
    tree = _module_ast(module)
    direct, modules = _resolver_symbols(tree)
    if not direct and not modules:
        return False
    for node in ast.walk(tree):
        if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        if node.name != AUTO_LOAD_SEAM_FUNCTION:
            continue
        return _calls_the_shared_resolver(node, direct, modules)
    return False


# ============================================================
# The auto-load path keeps its OWN guard — and reaches the shared
# head ELECTION through ``skill_head_selection``
# ================================================================


class TestTheAutoLoadPathKeepsItsOwnGuard:
    """The auto-load path keeps its OWN guard — and REACHES the shared
    head ELECTION.

    THE TRUTH (restated 2026-12-29; the claim this class used to
    carry was FALSE against the landed tree): the merge DID change
    ``context_messages.py`` — the P6 S1 selection landed, so the module
    now imports from ``.skill_head_selection`` and calls
    ``resolve_for_serving``. The auto-load seam therefore DOES reach the
    guard's shared head-ELECTION predicate (``is_shared_head_candidate``)
    — VIA ``skill_head_selection``, not by importing the guard half.

    WHAT REMAINS TRUE, AND IS STILL PINNED BELOW: the auto-load path
    keeps the VERSION-ONLY CROSS-SCOPE guard
    (``check_injected_skill_staleness``) and still does NOT call the new
    scope-local digest guard's OWN entry point — the
    ``skill_load_head_guard`` module is not imported by
    ``context_messages``. The two GUARDS stay independent; the shared
    ELECTION is now common ground.

    ENFORCED OVER CODE (round 2, C2): the two nodes below that carry
    the restated invariant do NOT read it off raw source text — they
    PARSE ``daemon/services/context_messages.py`` and assert that the
    auto-load seam's function CONTAINS A CALL to the shared resolver.
    Neither the seam's DOCSTRING nor the module-level IMPORT can
    satisfy that: only a call site can.  (The seam ships the call as
    ``await asyncio.to_thread(resolve_for_serving, ...)`` — the
    resolver is the CALLABLE PASSED TO the call.)
    """

    def test_the_auto_load_path_still_uses_the_version_only_guard(self):
        from daemon.services import context_messages

        source = inspect.getsource(context_messages)

        assert "check_injected_skill_staleness" in source
        assert "skill_load_head_guard" not in source

    def test_the_auto_load_guard_still_resolves_a_cross_scope_head(self):
        """The pre-existing guard's base is unchanged (and still
        CROSS-SCOPE — this seam does not silently re-point it)."""
        from daemon.services.skill_lineage_head import resolve_head_for_name

        assert "list_by_name_all_scopes" in inspect.getsource(
            resolve_head_for_name
        )

    def test_the_new_guard_is_not_imported_by_the_auto_load_path(self):
        from daemon.services import context_messages

        module_names = {
            name for name in dir(context_messages) if "head_guard" in name
        }
        assert module_names == set()

    def test_the_auto_load_reaches_the_shared_election_via_skill_head_selection(self):
        """THE RESTATED INVARIANT, ENFORCED (not merely prose): the
        auto-load path DOES reach the shared head ELECTION — THROUGH
        ``skill_head_selection``.

        The auto-load path is NOT untouched: it keeps its own
        version-only cross-scope guard (pinned above) AND it elects
        the head through the ONE shared resolver.

        ENFORCED OVER CODE (round 2, C2): the load-bearing assertion
        is an AST WALK of ``daemon/services/context_messages.py`` — the
        auto-load seam must CONTAIN A CALL to the shared resolver.  The
        raw-source substring check above cannot carry that (the
        DOCSTRING alone satisfies it), so it stays only as the weaker
        "the module mentions the resolver" statement.
        """
        from daemon.services import context_messages

        source = inspect.getsource(context_messages)

        # The MODULE reaches the shared resolver...
        assert "skill_head_selection" in source
        assert "resolve_for_serving" in source
        # ...and so does the AUTO-LOAD SEAM ITSELF (not merely the
        # module header): the head-preferred adapter calls it.
        seam_source = inspect.getsource(
            context_messages._head_preferred_auto_load_row
        )
        assert "resolve_for_serving" in seam_source
        # THE LOAD-BEARING HALF (round 2, C2): the seam CALLS the
        # shared resolver — asserted over the PARSED CODE, so neither
        # the seam's docstring nor the module-level import can satisfy
        # it.  Removing that call turns THIS node red.
        assert _auto_load_seam_calls_the_shared_resolver(context_messages), (
            "the auto-load seam (_head_preferred_auto_load_row) must CALL "
            "the shared resolver (resolve_for_serving) — the AST of "
            "daemon/services/context_messages.py shows no call site for "
            "it inside that function"
        )

    def test_the_shared_election_reached_is_the_guard_halves_own_predicate(self):
        """The election the auto-load path reaches IS the guard half's
        shared head-ELECTION predicate — the ONE rule set, reached VIA
        ``skill_head_selection`` (the guard half itself is NOT imported
        by ``context_messages``).

        ENFORCED OVER CODE (round 2, C2): the predicate identity alone
        would still hold if the auto-load seam STOPPED calling the
        shared election — so the seam's CALL is pinned here too, over
        the PARSED AST (a docstring or an import cannot satisfy it).
        """
        from daemon.services import context_messages
        from daemon.services import skill_head_selection as selection
        from daemon.services import skill_load_head_guard as guard_half

        assert (
            selection.guard_is_shared_head_candidate
            is guard_half.is_shared_head_candidate
        )
        # Reached THROUGH the selection module — not by a direct import.
        assert "skill_load_head_guard" not in inspect.getsource(
            context_messages
        )
        # THE CALL IS PINNED OVER CODE (round 2, C2): the seam that
        # reaches the shared ELECTION must actually CALL the shared
        # resolver.  Removing that call turns THIS node red.
        assert _auto_load_seam_calls_the_shared_resolver(context_messages), (
            "the auto-load seam (_head_preferred_auto_load_row) must CALL "
            "the shared resolver (resolve_for_serving) — the AST of "
            "daemon/services/context_messages.py shows no call site for "
            "it inside that function"
        )


# ============================================================
# F1 — ONE shared head election: the halves PROVABLY agree
# ============================================================
#
# The reviewer's BLOCKING F1: the guard half and the resolver half
# used to elect the reference head by TWO DIFFERENT rule sets, and
# they met on the live DB-row seam. Under an open A/B group the P5
# belt excluded BOTH group rows, the guard's head fell back to the
# stale ``generation=0`` clone, and the resolver-delivered arm became
# ``generation_mismatch`` — a TYPED REFUSAL of a body the resolver
# deliberately upgraded.
#
# THE FIX, and what these tests pin:
#
# * the candidate rules live in ONE place — the guard half's
#   ``is_shared_head_candidate`` — and BOTH halves elect through it
#   (the resolver with ``active_only=True``, the guard without; no
#   import cycle: the resolver already imported the guard half);
# * the resolver half gained the belt (the same both-repos-required
#   and degrade-to-not-shadowed rules the guard half applies);
# * the guard's typed refusal is DIRECTION-AWARE (the ruling-A
#   reconciliation): a body NEWER than the elected head is the cohort
#   running FORWARD — reported, never refused.
#
# MUTATION PROOF (run and restored byte-identically; see the module
# report for the counts):
#
#   M1 — delete the belt call from ``is_shared_head_candidate``:
#        the guard elects the ``ab_testing`` ARM (no active rule) while
#        the resolver elects the ACTIVE variant — the ids DIVERGE and
#        (1) goes red.
#   M2 — delete the ruling-A forward gate from
#        ``compare_served_to_head``: the guard TYPED-REFUSES the
#        delivered arm and (2) goes red.


class _GroupVariantsRepo:
    """Duck-typed ``SkillRepository`` double — the group's variants."""

    def __init__(self, variants: list[Any]) -> None:
        self._variants = variants

    def get_ab_variants(self, group: str) -> list[Any]:  # noqa: D102
        return list(self._variants)

    def list_by_name_all_scopes(self, name: str) -> list[Any]:  # noqa: D102
        return list(self._variants)

    def list_by_name(self, project_id: Any, name: str) -> list[Any]:  # noqa: D102
        return list(self._variants)


class _OpenAbTestRepo:
    """Duck-typed ``SkillABTestRepository`` double — ONE OPEN test."""

    def __init__(self, test: Any) -> None:
        self._test = test

    def get_by_group(self, group: str) -> Any:  # noqa: D102
        return self._test


def _open_ab_family() -> dict[str, Any]:
    """THE F1 SCENARIO — one name, one OPEN A/B group, three rows.

    ``stale``   gen 0  ``active``     no group     the STALE
               ``generation=0`` clone — the belt-fallback head.
    ``arm``     gen 3  ``ab_testing``  grp-open    the cohort ARM —
               the freshest SERVABLE row (what the serving path would
               deliver before the selection layer picks).
    ``variant`` gen 2  ``active``      grp-open    the second ACTIVE
               variant — the row that makes the group OPEN-SHADOWED
               (>= 2 same-name active variants in one open group).

    With the belt, BOTH group rows are excluded from head candidacy,
    so BOTH halves fall back to the ``generation=0`` clone as the
    REFERENCE head — and the resolver still delivers the cohort arm
    (ruling A preserves it).
    """
    stale = make_skill(
        skill_id="row-gen0-clone",
        generation=0,
        content="# The stale generation-0 clone body\n",
    )
    arm = make_skill(
        skill_id="row-gen3-arm",
        generation=3,
        status="ab_testing",
        ab_test_group="grp-open",
        content="# The cohort arm body\n",
    )
    variant = make_skill(
        skill_id="row-gen2-variant",
        generation=2,
        ab_test_group="grp-open",
        content="# The active variant body\n",
    )
    rows = [stale, arm, variant]
    skill_repo = _GroupVariantsRepo([arm, variant])
    ab_repo = _OpenAbTestRepo(SimpleNamespace(id="ab-1", resolved_at=None))
    return {
        "stale": stale,
        "arm": arm,
        "variant": variant,
        "rows": rows,
        "skill_repo": skill_repo,
        "ab_repo": ab_repo,
    }


class TestF1OneSharedHeadElection:
    """The two halves elect the reference head by ONE rule set."""

    @pytest.mark.asyncio
    async def test_the_halves_elect_the_same_head_in_an_open_ab_group(self):
        """ACCEPTANCE (1) — under an open A/B group (>= 2 same-name
        active variants) the resolver's elected head and the guard's
        elected head are THE SAME ROW.

        SCOPE OF THE ASSERTION (stated, not papered over): the repos
        are passed EXPLICITLY to BOTH halves here — the guard gets
        ``skill_repo`` + ``ab_test_repo``, and the resolver gets the
        same ``skill_repo`` + ``ab_test_repo`` — because the belt (the
        rule that makes the two halves agree under an open A/B group)
        needs BOTH repositories. A caller that passes only one (or
        none) gets NO belt on that side: the belt is SKIPPED, never
        fabricated (pinned by
        ``test_the_belt_is_skipped_when_the_ab_test_repo_is_absent``).
        In the production call shape the resolver's callers do not yet
        forward ``ab_test_repo`` — that call-site wiring is owned by a
        separate module; this row pins the ELECTION RULE, not the
        call-site wiring.
        """
        family = _open_ab_family()
        stale = family["stale"]
        arm = family["arm"]
        variant = family["variant"]
        rows = family["rows"]
        skill_repo = family["skill_repo"]
        ab_repo = family["ab_repo"]

        # Precondition: the belt really shadows BOTH group rows — this
        # test is not vacuous.
        from daemon.services.skill_deactivation import is_open_ab_shadowed

        assert is_open_ab_shadowed(arm, skill_repo, ab_repo)[0] is True
        assert is_open_ab_shadowed(variant, skill_repo, ab_repo)[0] is True

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        guard_report = await check_explicit_load_head(
            served=arm,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
            skill_repo=skill_repo,
            ab_test_repo=ab_repo,
        )
        resolution = resolve_for_serving(
            "lane-disk-sweep",
            PROJECT,
            skill_repo,
            rows=rows,
            ab_test_repo=ab_repo,
        )

        # THE SAME ROW — the belt-fallback generation=0 clone, elected
        # by BOTH halves through the ONE shared candidate predicate.
        assert guard_report.head_skill_id == stale.id
        assert resolution.head_row is not None
        assert str(resolution.head_row.id) == guard_report.head_skill_id
        assert resolution.head_row.id == stale.id

    @pytest.mark.asyncio
    async def test_no_typed_refusal_for_the_delivered_body(self):
        """ACCEPTANCE (2) — in the same scenario NO typed refusal is
        produced for the body the resolver delivered."""
        family = _open_ab_family()
        rows = family["rows"]
        arm = family["arm"]
        skill_repo = family["skill_repo"]
        ab_repo = family["ab_repo"]

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        guard_report = await check_explicit_load_head(
            served=arm,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
            skill_repo=skill_repo,
            ab_test_repo=ab_repo,
        )
        resolution = resolve_for_serving(
            "lane-disk-sweep",
            PROJECT,
            skill_repo,
            rows=rows,
            ab_test_repo=ab_repo,
        )

        # ``lane-disk-sweep`` IS in the EXECUTES registry, so the
        # refusal machinery is ARMED — and the delivered arm (newer
        # than the belt-fallback head) is still never refused.
        assert "lane-disk-sweep" in DESTRUCTIVE_SKILL_CLASS_EXECUTES
        assert guard_report.refusal is None
        assert resolution.refusal is None
        assert guard_report.outcome == OUTCOME_MISMATCH
        assert guard_report.mismatch_kind == MISMATCH_GENERATION

    @pytest.mark.asyncio
    async def test_the_delivered_body_is_not_the_generation_zero_clone(self):
        """ACCEPTANCE (3) — the delivered body is NOT the stale
        ``generation=0`` clone: the arc's cure survives."""
        family = _open_ab_family()
        rows = family["rows"]
        stale = family["stale"]
        arm = family["arm"]
        skill_repo = family["skill_repo"]
        ab_repo = family["ab_repo"]

        resolution = resolve_for_serving(
            "lane-disk-sweep",
            PROJECT,
            skill_repo,
            rows=rows,
            ab_test_repo=ab_repo,
        )

        assert resolution.row is arm
        assert resolution.row is not stale
        assert resolution.row.generation == 3
        # The arm is PRESERVED (ruling A), with the cohort-forward
        # warning — never flipped down to the generation=0 clone.
        assert resolution.action == ACTION_SERVE_SERVED
        assert resolution.reason == REASON_COHORT_FORWARD

    def test_the_resolver_elects_through_the_shared_predicate(self):
        """ONE enumeration surface — the resolver's head candidacy is a
        DELEGATION to the guard half's shared predicate, not a second
        copy of the rules."""
        from daemon.services import skill_head_selection as selection

        source = inspect.getsource(selection._is_head_candidate)
        assert "guard_is_shared_head_candidate" in source
        # No second copy of the servable / disposition / belt rules.
        assert "is_servable_skill" not in source
        assert "is_excluded_from_injection" not in source
        assert "is_open_ab_shadowed" not in source

    def test_no_import_cycle_guard_never_imports_the_resolver(self):
        """The guard half NEVER imports the resolver half (AST-checked,
        so a prose mention in a comment does not trip it)."""
        import ast

        import daemon.services.skill_load_head_guard as guard_module

        tree = ast.parse(inspect.getsource(guard_module))
        imported: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.append(node.module or "")
        offenders = [
            name
            for name in imported
            if "skill_head_selection" in (name or "")
        ]
        assert offenders == []

    @pytest.mark.asyncio
    async def test_the_belt_is_skipped_when_the_ab_test_repo_is_absent(self):
        """THE NO-FABRICATION RULE, pinned on the SHARED election.

        The belt (the open-A/B shadow filter) needs BOTH repositories.
        With ``ab_test_repo=None`` it is SKIPPED ENTIRELY — the rows
        are NOT shadow-guessed: the shared predicate admits them,
        exactly as the guard half has always done when the seam is
        half-wired.

        NOTE (stated, not papered over): with the belt SKIPPED the two
        halves do NOT necessarily elect the same row, and that is NOT
        the belt's doing — it is the resolver's own ``active`` rule (an
        ``ab_testing`` arm is never the head the resolver delivers),
        which the guard half does not share (there the arm may be the
        reference body the served body is compared against). The
        soundness suite pins that complementarity. What this row pins
        is the BELT: with the repos absent, NO row is excluded as
        shadowed, on either half.
        """
        family = _open_ab_family()
        stale = family["stale"]
        arm = family["arm"]
        variant = family["variant"]
        rows = family["rows"]
        skill_repo = family["skill_repo"]
        ab_repo = family["ab_repo"]

        # Precondition: the belt WOULD exclude both group rows.
        from daemon.services.skill_deactivation import is_open_ab_shadowed

        assert is_open_ab_shadowed(arm, skill_repo, ab_repo)[0] is True
        assert is_open_ab_shadowed(variant, skill_repo, ab_repo)[0] is True

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        # ── the guard half, half-wired: the belt is SKIPPED ──────
        report = await check_explicit_load_head(
            served=arm,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
            skill_repo=skill_repo,
            ab_test_repo=None,
        )
        assert report.head_skill_id == arm.id

        # ── the resolver half, half-wired: the belt is SKIPPED ───
        # (the ACTIVE variant is admitted — with the belt it would be
        # excluded and the head would fall back to the gen-0 clone).
        resolution = resolve_for_serving(
            "lane-disk-sweep",
            PROJECT,
            skill_repo,
            rows=rows,
            ab_test_repo=None,
        )
        assert resolution.head_row is not None
        assert resolution.head_row.id == variant.id
        assert resolution.head_row.id != stale.id

        # ── the SAME resolver with the belt ON: the belt applies ──
        with_belt = resolve_for_serving(
            "lane-disk-sweep",
            PROJECT,
            skill_repo,
            rows=rows,
            ab_test_repo=ab_repo,
        )
        assert with_belt.head_row is not None
        assert with_belt.head_row.id == stale.id


class TestF2PreSelectionBody:
    """F2 — the BACKWARD case (a stale body this load WOULD have
    served) becomes DETECTABLE, and never produces a refusal of the
    served body."""

    @pytest.mark.asyncio
    async def test_one_load_bumps_the_mismatch_counter_at_most_once(self):
        """THE COUNTER COUNTS LOADS, NOT OBSERVATIONS.

        Two legs, one explicit load each:

        * leg A — the pre-selection body IS the served body (the seam
          hands the guard the very body it served) and BOTH are stale:
          ONE physical staleness observed twice ⇒ the counter is 1;
        * leg B — the pre-selection body is stale while the served body
          IS the head (the BACKWARD case): the pre-selection
          observation is the only evidence ⇒ the counter is 1.
        """
        stale = make_skill(
            skill_id="row-gen0-stale",
            generation=0,
            content="# The stale body\n",
        )
        head_row = make_skill(
            skill_id="row-gen3-head",
            generation=3,
            content="# The head body\n",
        )
        rows = [stale, head_row]

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        # ── leg A: served == pre-selection, both stale ───────────
        reset_head_mismatch_total()
        report_a = await check_explicit_load_head(
            served=stale,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
            pre_selection_body=stale,
        )
        assert report_a.outcome == OUTCOME_MISMATCH
        # The pre-selection verdict is still REPORTED truthfully...
        assert report_a.pre_selection_outcome == OUTCOME_MISMATCH
        assert report_a.pre_selection_mismatch_kind == MISMATCH_GENERATION
        # ... but the load is counted ONCE.
        assert get_head_mismatch_total() == 1

        # ── leg B: served is the head, the pre-selection body is stale
        reset_head_mismatch_total()
        report_b = await check_explicit_load_head(
            served=head_row,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
            pre_selection_body=stale,
        )
        assert report_b.outcome == OUTCOME_MATCH
        assert report_b.pre_selection_outcome == OUTCOME_MISMATCH
        assert report_b.pre_selection_mismatch_kind == MISMATCH_GENERATION
        assert get_head_mismatch_total() == 1
        reset_head_mismatch_total()

    @pytest.mark.asyncio
    async def test_the_pre_selection_mismatch_is_reported_and_refusal_stays_none(
        self,
    ):
        """A stale PRE-selection body and a fresh served body: the
        report shows the pre-selection mismatch AND ``refusal`` is
        None."""
        stale = make_skill(
            skill_id="row-gen0-stale",
            generation=0,
            content="# The stale pre-selection body\n",
        )
        fresh = make_skill(
            skill_id="row-gen3-fresh",
            generation=3,
            content="# The fresh served body\n",
        )
        rows = [stale, fresh]

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        report = await check_explicit_load_head(
            served=fresh,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
            pre_selection_body=stale,
        )

        # The SERVED verdict is a match against the same head the
        # resolver would elect.
        assert report.outcome == OUTCOME_MATCH
        assert report.head_skill_id == fresh.id
        # ... and the PRE-selection verdict is the DETECTED backward
        # case.
        assert report.pre_selection_outcome == OUTCOME_MISMATCH
        assert report.pre_selection_mismatch_kind == MISMATCH_GENERATION
        # THE REFUSAL IS ABOUT ``served`` ONLY — a stale PRE-selection
        # body never refuses the served body (the name IS destructive).
        assert report.refusal is None

    @pytest.mark.asyncio
    async def test_no_pre_selection_body_means_the_fields_stay_empty(self):
        """Without a pre-selection body the report's new fields are
        their defaults (``""`` / ``None``)."""
        fresh = make_skill(
            skill_id="row-gen3-fresh",
            generation=3,
            content="# The fresh served body\n",
        )
        stale = make_skill(
            skill_id="row-gen0-stale",
            generation=0,
            content="# The stale body\n",
        )
        rows = [stale, fresh]

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        report = await check_explicit_load_head(
            served=stale,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
        )

        assert report.pre_selection_outcome == ""
        assert report.pre_selection_mismatch_kind is None

    @pytest.mark.asyncio
    async def test_one_resolution_two_comparisons(self, monkeypatch):
        """The head is resolved ONCE even when the pre-selection body
        is observed — never twice."""
        import daemon.services.skill_load_head_guard as guard_module

        stale = make_skill(skill_id="row-gen0-stale", generation=0)
        fresh = make_skill(
            skill_id="row-gen3-fresh",
            generation=3,
            content="# The fresh body\n",
        )
        rows = [stale, fresh]
        calls: list[Any] = []
        real_resolve = guard_module.resolve_head_with_scope_class

        def spy(rows_arg: Any, **kwargs: Any) -> Any:
            calls.append(kwargs.get("name"))
            return real_resolve(rows_arg, **kwargs)

        monkeypatch.setattr(
            guard_module, "resolve_head_with_scope_class", spy
        )

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        await check_explicit_load_head(
            served=fresh,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
            pre_selection_body=stale,
        )

        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_the_backward_case_fires_the_detection_counter(self):
        """The pre-selection mismatch bumps the mismatch counter — the
        backward case is DETECTABLE (the served verdict here is a
        MATCH, so the single hit IS the pre-selection detection)."""
        reset_head_mismatch_total()
        stale = make_skill(
            skill_id="row-gen0-stale",
            generation=0,
            content="# The stale pre-selection body\n",
        )
        fresh = make_skill(
            skill_id="row-gen3-fresh",
            generation=3,
            content="# The fresh served body\n",
        )
        rows = [stale, fresh]

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        report = await check_explicit_load_head(
            served=fresh,
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
            pre_selection_body=stale,
        )

        assert report.outcome == OUTCOME_MATCH
        assert get_head_mismatch_total() == 1
        reset_head_mismatch_total()

    @pytest.mark.asyncio
    async def test_the_detection_line_is_emitted_with_a_stable_event(
        self, caplog
    ):
        """The pre-selection detection line carries its own stable
        event name."""
        stale = make_skill(
            skill_id="row-gen0-stale",
            generation=0,
            content="# The stale pre-selection body\n",
        )
        fresh = make_skill(
            skill_id="row-gen3-fresh",
            generation=3,
            content="# The fresh served body\n",
        )
        rows = [stale, fresh]

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        with caplog.at_level(logging.WARNING):
            await check_explicit_load_head(
                served=fresh,
                skill_name="lane-disk-sweep",
                project_id=PROJECT,
                load_class=LOAD_CLASS_DB_ROW,
                rows_provider=rows_provider,
                pre_selection_body=stale,
            )

        events = [
            record.event
            for record in caplog.records
            if hasattr(record, "event")
        ]
        assert "skill_explicit_load_pre_selection_mismatch" in events


class TestF6TheBeltRunsOffTheEventLoop:
    """F6 — the P5 belt's SYNC A/B reads happen OFF the event loop."""

    @pytest.mark.asyncio
    async def test_the_resolution_runs_in_a_worker_thread(self, monkeypatch):
        """``check_explicit_load_head`` runs the head resolution (the
        DB-touching part) through ``asyncio.to_thread``."""
        import threading

        import daemon.services.skill_load_head_guard as guard_module

        rows = [make_skill(skill_id="row-0", generation=0)]
        seen: dict[str, int] = {}
        real_resolve = guard_module.resolve_head_with_scope_class

        def spy(rows_arg: Any, **kwargs: Any) -> Any:
            seen["thread"] = threading.get_ident()
            return real_resolve(rows_arg, **kwargs)

        monkeypatch.setattr(
            guard_module, "resolve_head_with_scope_class", spy
        )

        async def rows_provider(name: str, project_id: Any) -> list[Any]:
            return rows

        await check_explicit_load_head(
            served=rows[0],
            skill_name="lane-disk-sweep",
            project_id=PROJECT,
            load_class=LOAD_CLASS_DB_ROW,
            rows_provider=rows_provider,
        )

        assert seen["thread"] != threading.get_ident()

    def test_the_belt_rules_survive_the_async_wrap(self):
        """The both-repos-required and degrade-to-not-shadowed rules are
        still IN the shared predicate (not lost in the async wrap)."""
        import daemon.services.skill_load_head_guard as guard_module

        source = inspect.getsource(guard_module.is_shared_head_candidate)
        assert "skill_repo is not None and ab_test_repo is not None" in source
        assert "shadowed = False" in source


class TestF5TheGatedCrossScopeGather:
    """F5 — a skill OUTSIDE the destructive registry never pays the
    cross-scope query."""

    def test_a_non_registry_skill_issues_no_cross_scope_query(self):
        """The auto-load path's gather for a non-registry skill is
        SCOPE-LOCAL only."""
        from daemon.services import skill_head_selection as selection

        calls: list[tuple[str, str]] = []

        class _RecordingRepo:
            def list_by_name_all_scopes(self, name: str) -> list[Any]:
                calls.append(("all_scopes", name))
                return []

            def list_by_name(self, project_id: Any, name: str) -> list[Any]:
                calls.append(("scoped", name))
                return [
                    make_skill(
                        skill_id="row-0",
                        name=name,
                        generation=0,
                    )
                ]

        resolution = selection.resolve_for_serving(
            "some-plain-non-registry-skill",
            PROJECT,
            _RecordingRepo(),
        )

        assert ("all_scopes", "some-plain-non-registry-skill") not in calls
        assert calls == [("scoped", "some-plain-non-registry-skill")]
        # The resolution still worked on the scope-local view.
        assert resolution.row is not None

    def test_a_registry_skill_still_gathers_cross_scope(self):
        """The gate is on the REGISTRY, not a blanket removal: a
        destructive-class name still gathers every scope."""
        from daemon.services import skill_head_selection as selection

        calls: list[tuple[str, str]] = []

        class _RecordingRepo:
            def list_by_name_all_scopes(self, name: str) -> list[Any]:
                calls.append(("all_scopes", name))
                return [
                    make_skill(
                        skill_id="row-foreign",
                        name=name,
                        generation=4,
                        project_id=OTHER_PROJECT,
                    )
                ]

            def list_by_name(self, project_id: Any, name: str) -> list[Any]:
                calls.append(("scoped", name))
                return []

        selection.resolve_for_serving(
            "lane-disk-sweep", PROJECT, _RecordingRepo()
        )

        assert calls == [("all_scopes", "lane-disk-sweep")]

    def test_the_gather_gates_on_the_class_registry(self):
        """The ONE enumeration surface is the gate."""
        from daemon.services import skill_class_registry
        from daemon.services import skill_head_selection as selection

        source = inspect.getsource(selection.gather_family_rows)
        assert "is_destructive_class_skill" in source
        # ... and the registry really holds the destructive names.
        assert skill_class_registry.is_destructive_class_skill(
            "lane-disk-sweep"
        )
        assert not skill_class_registry.is_destructive_class_skill(
            "some-plain-non-registry-skill"
        )


class TestF7TheUnifiedMarkerSpecToken:
    """F7 — the marker-spec token is ONE token across BOTH halves."""

    def test_the_resolver_helper_returns_the_guard_token(self):
        from daemon.services import skill_head_selection as selection
        from daemon.services.skill_load_head_guard import (
            PROTECTION_MARKERS_STATUS_UNRESOLVED,
        )

        assert selection.MARKER_SPEC_UNRESOLVED == "marker_spec_unavailable"
        assert selection.MARKER_SPEC_UNRESOLVED == (
            PROTECTION_MARKERS_STATUS_UNRESOLVED
        )

    def test_the_b4_branch_still_compares_on_the_constant(self):
        """The resolver's B4 branch compares
        ``status == MARKER_SPEC_UNRESOLVED`` and still fires."""
        from daemon.services import skill_head_selection as selection

        source = inspect.getsource(selection._resolve_rows)
        assert "status == MARKER_SPEC_UNRESOLVED" in source

    def test_an_unresolvable_spec_reports_the_unified_token(
        self, monkeypatch, tmp_path
    ):
        from daemon.services import skill_head_selection as selection

        selection.reset_marker_spec_cache()
        monkeypatch.setattr(
            selection, "_repo_root", lambda: tmp_path, raising=False
        )
        selection.reset_marker_spec_cache()

        assert selection.load_destructive_marker_spec() is None
        assert selection.marker_spec_status("lane-disk-sweep") == (
            "marker_spec_unavailable"
        )
        assert selection.marker_spec_status("lane-disk-sweep") == (
            selection.MARKER_SPEC_UNRESOLVED
        )
        selection.reset_marker_spec_cache()
