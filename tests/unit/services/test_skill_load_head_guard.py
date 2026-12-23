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

import inspect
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
    DESTRUCTIVE_PROTECTION_MARKERS,
    DESTRUCTIVE_SKILL_CLASS_DELEGATING,
    DESTRUCTIVE_SKILL_CLASS_EXECUTES,
    EXECUTABILITY_NOT_IN_REGISTRY,
    EXECUTABILITY_UNRESOLVED_BY_SEAM,
    LOAD_CLASS_DB_ROW,
    LOAD_CLASS_FILE_SOURCE,
    LOAD_CLASS_PF_FILE_CANON,
    MISMATCH_DIGEST,
    MISMATCH_GENERATION,
    OUTCOME_AB_ARM_ALLOCATION,
    OUTCOME_BODY_IDENTICAL,
    OUTCOME_ERROR,
    OUTCOME_HEAD_UNRESOLVABLE,
    OUTCOME_MATCH,
    OUTCOME_MISMATCH,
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
    load_disk_class_registry,
    missing_protection_markers,
    reset_head_mismatch_total,
    resolve_scope_local_servable_head,
)
from daemon.services.skill_lineage_head import compare_versions

PROJECT = "83da04de-a410-4fb5-9e92-251a99d28a52"
OTHER_PROJECT = "71931ae0-0000-0000-0000-000000000000"

#: The class-level registry this seam READS (never copies).
CLASS_REGISTRY_PATH = (
    Path(__file__).resolve().parents[3]
    / "scripts"
    / "maintenance"
    / "disk_class_budget.py"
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
    """Zero the guard's module-level counter around every test."""
    reset_head_mismatch_total()
    yield
    reset_head_mismatch_total()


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

    def test_the_missing_protection_markers_are_named(self):
        body = "# Body with no fence vocabulary at all\n"
        missing = missing_protection_markers("lane-disk-sweep", body)

        assert "REFUSED_PROTECTED" in missing
        assert "FENCE_OK" in missing
        assert "disk_sweep_fence.sh" in missing

    def test_a_body_carrying_every_marker_reports_none_missing(self):
        body = "\n".join(
            DESTRUCTIVE_PROTECTION_MARKERS["lane-disk-sweep"]
        ) + "\n"

        assert missing_protection_markers("lane-disk-sweep", body) == ()

    def test_an_unclassified_family_has_no_protection_markers(self):
        assert (
            missing_protection_markers("post-fold-residue-sweep", "# Body\n")
            == ()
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
        # The event name carries NO "refused" token — this wave refuses nothing.
        assert not any(
            "refus" in str(event).lower() for event in events if event
        )
        assert get_head_mismatch_total() == 1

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
    """The guard OBSERVES. It never changes what is served."""

    @pytest.mark.asyncio
    async def test_the_stale_body_is_still_served(self):
        """The whole point of WARN mode: the load is UNCHANGED."""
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

        # The stale body is STILL SERVED — the guard reported, it did not refuse.
        assert text and "The stale body" in text
        assert "The evolved body" not in text
        assert ids == ["row-0"]
        assert get_head_mismatch_total() == 1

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
        assert "REFUSED_PROTECTED" in message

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
# The auto-load path is UNCHANGED
# ================================================================


class TestTheAutoLoadPathIsUnchanged:
    """The auto-load path keeps its version-only guard — untouched.

    This wave changed NOTHING in ``context_messages.py``: the
    auto-load seam still consults ``check_injected_skill_staleness``
    (the CROSS-SCOPE, VERSION-ONLY guard) and never the new scope-local
    digest guard. The two seams stay independent.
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
