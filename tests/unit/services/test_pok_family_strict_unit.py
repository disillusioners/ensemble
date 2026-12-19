"""POK strict family-membership corpus (commission pok-family-count-strict).

Mutation-proven strict-count pin + distilled census-structure pin + strict
refusal behaviour. In-memory SQLite engine only (no InstanceManager, no
live store, no network/DB).

asyncio_mode=auto (pyproject).
"""

from __future__ import annotations

import pytest
from sqlalchemy.engine import create_engine
from sqlmodel import SQLModel

import daemon.repositories.pok.models  # noqa: F401 — register the tables
import daemon.repositories.pok.models as _pok_models
import daemon.services.pok_service as _pok_service
from daemon.repositories.pok.models import (
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.services.pok_service import (
    POKError,
    POKService,
    POK_FAMILY_MAX,
    content_hash,
)


@pytest.fixture()
def svc():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(
        engine,
        tables=[
            ProjectOperatingKnowledge.__table__,
            ProjectOperatingKnowledgeEmbedding.__table__,
        ],
    )
    return POKService(engine)


# ── Class A — mutation-proven strict-count legs ──────────────────────────


class TestStrictFamilyCount:
    def test_longer_family_never_inflates_a_shorter_family(self, svc: POKService) -> None:
        svc.upsert(project_id="p1", slug="skill-01-a", body="a", agent_id="d")
        svc.upsert(project_id="p1", slug="skill-02-b", body="b", agent_id="d")
        svc.upsert(project_id="p1", slug="skill-e6-01-x", body="c", agent_id="d")
        # strict: skill counts only its own true members (2), not the
        # longer family's row. The old prefix counter returned 3.
        assert svc._repo.count_active_in_family("p1", "skill") == 2
        assert svc._repo.count_active_in_family("p1", "skill-e6") == 1

    def test_unnumbered_slug_has_no_family_and_never_counts(self, svc: POKService) -> None:
        svc.upsert(project_id="p1", slug="verify-01-a", body="a", agent_id="d")
        svc.upsert(project_id="p1", slug="verify-something-unnumbered", body="b", agent_id="d")
        assert svc._repo.count_active_in_family("p1", "verify") == 1

    def test_hyphenated_head_is_its_own_family(self, svc: POKService) -> None:
        svc.upsert(project_id="p1", slug="prompt-assent-01-x", body="a", agent_id="d")
        svc.upsert(project_id="p1", slug="prompt-01-y", body="b", agent_id="d")
        assert svc._repo.count_active_in_family("p1", "prompt-assent") == 1
        assert svc._repo.count_active_in_family("p1", "prompt") == 1

    def test_family_key_helper_agrees_with_the_service_helper(self, svc: POKService) -> None:
        battery = [
            "skill-01-a",
            "skill-e6-01-x",
            "prompt-assist-01-x",
            "snapshot-l3-02-y",
            "verify-something-unnumbered",
            "artifact-is-container-image",
            "over-cap-01-m",
            "gc-p4-03-x",
            "guard-inv-04-y",
            "packs-01-z",
            "skillab-02-b",
            "model-catalogs-not-drift",
            "prompt-assent-01-x",
            "group-chat-03-y",
        ]
        for s in battery:
            assert _pok_models.pok_family_key(s) == _pok_service._slug_family(s), s

    def test_family_key_helper_returns_none_without_ordinal(self) -> None:
        assert _pok_models.pok_family_key("verify-something-unnumbered") is None
        assert _pok_models.pok_family_key("artifact-is-container-image") is None
        assert _pok_models.pok_family_key("model-catalogs-not-drift") is None


# ── Class B — distilled census-structure pin ─────────────────────────────

#: The HISTORICAL admission bound the 2026-11-23 census was taken under.
#: The live default moved to 4 with the pok-store-tooling managed key
#: (``limits.pok_family_max``) on 2026-12-19 and to 6 with the front-door
#: ruling (ADJ 1) the same day, so the census STRUCTURE pins
#: below read against this explicit bound instead of the moving module
#: constant: the census is a dated measurement, and re-reading it under a
#: new bound would silently change what the pin measures. The dynamic
#: legs (Class A / C) keep using ``POK_FAMILY_MAX`` and must stay green at
#: ANY bound.
CENSUS_BOUND = 3

CENSUS_STRICT = {
    "skill": 3,
    "stage": 2,
    "verify": 2,
    "promote": 3,
    "worktree": 3,
    "guard": 1,
    "mutation": 3,
    "pack": 1,
    "prompt-assent": 4,
    "release": 3,
    "gc-p4": 3,
    "packs": 1,
    "skillab": 3,
    "gc-gate": 3,
    "git": 2,
    "group-chat": 3,
    "guard-inv": 4,
    "regate": 2,
    "review": 3,
    "rogue": 1,
    "sonic": 2,
}


def _rebound(svc: POKService, bound: int) -> POKService:
    """The SAME engine under an explicit family bound (the census's own).

    A fresh service over ``svc._repo``'s engine — the census-structure
    legs must measure the dated census, not whatever the live default is.
    """
    return POKService(svc._repo._engine, family_max=bound)


def _seed_family(svc: POKService, family: str, n: int, longer: bool = True) -> list[str]:
    slugs = [f"{family}-{i + 1:02d}-m" for i in range(n)]
    for i, slug in enumerate(slugs):
        svc._repo.insert(
            ProjectOperatingKnowledge(
                project_id=f"proj-{family}",
                slug=slug,
                body=f"member {i}",
                content_sha256=content_hash(f"member {i}"),
                created_by_agent="d",
            )
        )
    longer_slugs = []
    if longer:
        svc._repo.insert(
            ProjectOperatingKnowledge(
                project_id=f"proj-{family}",
                slug=f"{family}-longer-01-x",
                body="longer",
                content_sha256=content_hash("longer"),
                created_by_agent="d",
            )
        )
        longer_slugs.append(f"{family}-longer-01-x")
    return slugs + longer_slugs


class TestCensusStructureStrictMembership:
    @pytest.mark.parametrize("family", sorted(CENSUS_STRICT))
    def test_census_strict_count_exact(self, svc: POKService, family: str) -> None:
        n = CENSUS_STRICT[family]
        fixture = _seed_family(svc, family, n, longer=True)
        pid = f"proj-{family}"
        strict_count = svc._repo.count_active_in_family(pid, family)
        assert strict_count == n, (family, strict_count, n)
        # discriminating: old prefix-superset count is strictly greater
        prefix_count = sum(1 for s in fixture if s.startswith(family + "-"))
        assert prefix_count > strict_count, (family, prefix_count, strict_count)

    def test_census_shape_two_over_three_nineteen_at_or_under(self) -> None:
        over = [f for f, n in CENSUS_STRICT.items() if n > CENSUS_BOUND]
        at_or_under = [f for f, n in CENSUS_STRICT.items() if n <= CENSUS_BOUND]
        assert len(over) == 2, over
        assert len(at_or_under) == 19, at_or_under
        # 21 total
        assert len(CENSUS_STRICT) == 21

    def test_the_same_census_has_no_breach_at_the_new_default_bound(self) -> None:
        """Re-derived at the CURRENT default (6 since the 2026-12-19
        front-door ruling, ADJ 1): no family in the dated census is OVER
        it, and none is exactly AT it (the historical breaches —
        guard-inv and prompt-assent at 4 each — are now strictly UNDER).
        Same census, new bound — the structure pin above stays a dated
        measurement."""
        assert POK_FAMILY_MAX == 6
        over = [f for f, n in CENSUS_STRICT.items() if n > POK_FAMILY_MAX]
        at = sorted(f for f, n in CENSUS_STRICT.items() if n == POK_FAMILY_MAX)
        assert over == []
        assert at == []
        # the two historical breaches sit UNDER the new bound now
        assert CENSUS_STRICT["guard-inv"] < POK_FAMILY_MAX
        assert CENSUS_STRICT["prompt-assent"] < POK_FAMILY_MAX

    @pytest.mark.parametrize(
        "family", [f for f, n in CENSUS_STRICT.items() if n < CENSUS_BOUND]
    )
    def test_phantom_dissolution_admitted(self, svc: POKService, family: str) -> None:
        # Under an explicit HISTORICAL-bound service (the census's own 3):
        # the structure pin is about the census, not the live default.
        svc = _rebound(svc, CENSUS_BOUND)
        n = CENSUS_STRICT[family]
        _seed_family(svc, family, n, longer=True)
        pid = f"proj-{family}"
        # family holds n (<3) true members -> a new write is admitted
        out = svc.upsert(project_id=pid, slug=f"{family}-{n + 1:02d}-z", body="new", agent_id="d")
        assert out.action == "created"

    @pytest.mark.parametrize(
        "family", [f for f, n in CENSUS_STRICT.items() if n == CENSUS_BOUND]
    )
    def test_at_three_refused_with_live_count_three(self, svc: POKService, family: str) -> None:
        svc = _rebound(svc, CENSUS_BOUND)
        n = CENSUS_STRICT[family]
        _seed_family(svc, family, n, longer=True)
        pid = f"proj-{family}"
        with pytest.raises(POKError) as ei:
            svc.upsert(project_id=pid, slug=f"{family}-{n + 1:02d}-z", body="new", agent_id="d")
        assert ei.value.code == "pok_family_full"
        assert ei.value.details["active_count"] == CENSUS_BOUND
        msg = ei.value.message
        assert f"holds {CENSUS_BOUND} active entries" in msg
        assert "active family members" in msg


# ── Class C — strict refusal behaviour ───────────────────────────────────


class TestStrictRefusalBehaviour:
    """The refusal legs are BOUND-GENERIC: they seed ``POK_FAMILY_MAX``
    members and assert the next write refuses, so they stay green at any
    managed bound (3 before pok-store-tooling, 4 at the managed key's
    landing, 6 as the default now)."""

    def test_next_member_into_a_full_family_refuses(self, svc: POKService) -> None:
        for i in range(POK_FAMILY_MAX):
            svc.upsert(project_id="p1", slug=f"rf-{i + 1:02d}-m", body=f"m{i}", agent_id="d")
        with pytest.raises(POKError) as ei:
            svc.upsert(
                project_id="p1",
                slug=f"rf-{POK_FAMILY_MAX + 1:02d}-z",
                body="z",
                agent_id="d",
            )
        assert ei.value.code == "pok_family_full"
        assert ei.value.details["family"] == "rf"
        assert ei.value.details["active_count"] == POK_FAMILY_MAX
        assert ei.value.details["archive_needed"] == 1
        msg = ei.value.message
        assert "active family members" in msg
        for i in range(POK_FAMILY_MAX):
            assert f"rf-{i + 1:02d}-m" in msg

    def test_refusal_names_true_members_only(self, svc: POKService) -> None:
        for i in range(POK_FAMILY_MAX):
            svc.upsert(project_id="p1", slug=f"strictdemo-{i + 1:02d}-a", body=f"m{i}", agent_id="d")
        svc.upsert(project_id="p1", slug="strictdemo-x-01-y", body="longer", agent_id="d")
        with pytest.raises(POKError) as ei:
            svc.upsert(
                project_id="p1",
                slug=f"strictdemo-{POK_FAMILY_MAX + 1:02d}-z",
                body="z",
                agent_id="d",
            )
        assert ei.value.code == "pok_family_full"
        msg = ei.value.message
        members = ei.value.details["members"]
        for i in range(POK_FAMILY_MAX):
            assert f"strictdemo-{i + 1:02d}-a" in msg
            assert f"strictdemo-{i + 1:02d}-a" in members
        assert "strictdemo-x-01-y" not in msg
        assert "strictdemo-x-01-y" not in members
        assert ei.value.details["active_count"] == POK_FAMILY_MAX

    def test_genuinely_over_families_still_refuse(self, svc: POKService) -> None:
        for fam in ("guard-inv", "prompt-assent"):
            pid = f"proj-{fam}"
            for i in range(POK_FAMILY_MAX + 1):
                svc._repo.insert(
                    ProjectOperatingKnowledge(
                        project_id=pid,
                        slug=f"{fam}-{i + 1:02d}-m",
                        body=f"seeded {i}",
                        content_sha256=content_hash(f"seeded {i}"),
                        created_by_agent="developer",
                    )
                )
            assert svc._repo.count_active_in_family(pid, fam) == POK_FAMILY_MAX + 1
            with pytest.raises(POKError) as ei:
                svc.upsert(
                    project_id=pid,
                    slug=f"{fam}-{POK_FAMILY_MAX + 2:02d}-m",
                    body="new",
                    agent_id="d",
                )
            assert ei.value.code == "pok_family_full"
            assert ei.value.details["active_count"] == POK_FAMILY_MAX + 1
            assert ei.value.details["archive_needed"] == 2
            assert "over the bound by 1" in ei.value.message

    def test_a_family_one_below_the_bound_is_one_write_away(self, svc: POKService) -> None:
        # holding bound-1 admits the bound-th
        for i in range(POK_FAMILY_MAX - 1):
            svc.upsert(project_id="p2", slug=f"at3-{i + 1:02d}-a", body=f"a{i}", agent_id="d")
        out = svc.upsert(
            project_id="p2",
            slug=f"at3-{POK_FAMILY_MAX:02d}-c",
            body="c",
            agent_id="d",
        )
        assert out.action == "created"
        # holding exactly the bound refuses the next
        with pytest.raises(POKError) as ei:
            svc.upsert(
                project_id="p2",
                slug=f"at3-{POK_FAMILY_MAX + 1:02d}-d",
                body="d",
                agent_id="d",
            )
        assert ei.value.code == "pok_family_full"

    def test_supersede_remains_count_preserving(self, svc: POKService) -> None:
        for i in range(POK_FAMILY_MAX):
            svc.upsert(project_id="p1", slug=f"sp-{i + 1:02d}-m", body=f"m{i}", agent_id="d")
        swapped = svc.upsert(project_id="p1", slug="sp-01-m", body="m0 v2", agent_id="d")
        assert swapped.action == "superseded"
        assert svc._repo.count_active_in_family("p1", "sp") == POK_FAMILY_MAX
        with pytest.raises(POKError) as ei:
            svc.upsert(project_id="p1", slug="sp-04-z", body="z", agent_id="d")
        assert ei.value.code == "pok_family_full"
