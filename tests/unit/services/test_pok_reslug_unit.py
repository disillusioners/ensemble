"""``POKService.reslug`` unit corpus (pok-store-tooling, ADJ 2).

The curator RE-SLUG verb: rename an ACTIVE row's slug IN PLACE — one
transaction, one append-only ``EXECUTION`` ledger note, identity/body/
digest/status/lineage counters untouched.

Legs:

* HAPPY PATH — same row id, body + ``content_sha256`` unchanged, the
  lineage counters unchanged, findable by the NEW slug and NOT by the
  OLD slug, the audit note records old → new + the reason + the curator,
  and the old slug is FREE for reuse (a later write under it is a FRESH
  row, not a revival);
* LINEAGE — a superseded chain moves WHOLE (the ancestors follow the
  head), so ``lineage()`` still walks the chain and the old slug is
  fully released;
* REFUSALS — non-curator, empty reason, slug grammar / oversize,
  new == old (no-op), unknown old slug (``pok_not_found``), archived and
  superseded old slug (typed, naming the status), an ACTIVE collision
  (naming the slug), a collision against an ARCHIVED row (the documented
  any-row policy), the family bound, and the default project;
* OLD-SLUG POINTER — after a rename, a curator lookup on the old slug
  raises ``pok_slug_renamed`` naming the new one (from ``pok_curate``
  AND from ``pok_reslug``), a rename CHAIN is followed, and the
  ``pok_not_found`` fallback survives when no rename note exists;
* FAMILY ADMISSION — a rename INTO a full family refuses
  (``pok_family_full``, naming the bound + members), room admits, and a
  SAME-family rename is always allowed (the count cannot move).

In-memory SQLite engine only (no InstanceManager, no live store, no
network/DB). asyncio_mode=auto (pyproject).
"""

from __future__ import annotations

import pytest
from sqlalchemy.engine import create_engine
from sqlmodel import SQLModel

import daemon.repositories.pok.models  # noqa: F401 — register the tables
from daemon.repositories.pok.models import (
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.services.pok_service import (
    POKError,
    POK_FAMILY_MAX,
    POK_SLUG_MAX_CHARS,
    POKService,
    RESLUG_REASON_PREFIX,
    content_hash,
)


PROJECT = "p1"


def _engine():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(
        engine,
        tables=[
            ProjectOperatingKnowledge.__table__,
            ProjectOperatingKnowledgeEmbedding.__table__,
            POKWriteGateLedger.__table__,
        ],
    )
    return engine


@pytest.fixture()
def svc() -> POKService:
    return POKService(_engine())


def _write(svc: POKService, slug: str, body: str = "the fact") -> ProjectOperatingKnowledge:
    return svc.upsert(
        project_id=PROJECT, slug=slug, body=body, reason="the invariant", agent_id="developer"
    ).entry


def _ledger_notes(svc: POKService) -> list[POKWriteGateLedger]:
    return [
        row
        for row in svc._repo.query_ledger(PROJECT, phase="EXECUTION", limit=None)
        if (row.reason or "").startswith(RESLUG_REASON_PREFIX)
    ]


# ── the happy path ───────────────────────────────────────────────────────


class TestHappyPath:
    def test_the_row_is_renamed_in_place_and_nothing_else_moves(
        self, svc: POKService
    ) -> None:
        row = _write(svc, "pipeline-01-merge-ci", "Merging to master triggers CI.")
        before = svc._repo.get(row.id)
        assert before is not None
        renamed = svc.reslug(
            PROJECT,
            "pipeline-01-merge-ci",
            "pipeline-02-merge-ci",
            "the ordinal was wrong — this is the second pipeline fact",
            agent_id="leader",
        )
        # SAME row: identity, body, digest, status and counters untouched
        assert renamed.id == row.id
        assert renamed.slug == "pipeline-02-merge-ci"
        assert renamed.body == before.body
        assert renamed.content_sha256 == before.content_sha256 == content_hash(before.body)
        assert renamed.status == "active"
        assert renamed.superseded_by_id is None
        assert renamed.verify_count == before.verify_count
        assert renamed.access_count == before.access_count
        assert renamed.updated_at  # stamped
        # findable by the NEW slug, in BOTH scopes
        assert svc._repo.resolve_slug_row(PROJECT, "pipeline-02-merge-ci", scope="active").id == row.id
        assert svc._repo.resolve_slug_row(PROJECT, "pipeline-02-merge-ci", scope="owner").id == row.id
        # NOT findable by the OLD slug, in either scope
        assert svc._repo.resolve_slug_row(PROJECT, "pipeline-01-merge-ci", scope="active") is None
        assert svc._repo.resolve_slug_row(PROJECT, "pipeline-01-merge-ci", scope="owner") is None

    def test_the_audit_note_records_old_new_reason_and_actor(
        self, svc: POKService
    ) -> None:
        row = _write(svc, "verify-01-a")
        svc.reslug(
            PROJECT,
            "verify-01-a",
            "verify-02-b",
            "the family ordinal is 02, not 01",
            agent_id="project-manager",
        )
        notes = _ledger_notes(svc)
        assert len(notes) == 1
        note = notes[0]
        # the ledger phase vocabulary is CLOSED: an EXISTING phase, no gate
        assert note.phase == "EXECUTION"
        assert note.gate_id is None
        assert note.entry_id == row.id
        assert note.target_slug == "verify-01-a"
        assert note.candidate_slug == "verify-02-b"
        assert "old=verify-01-a" in note.reason and "new=verify-02-b" in note.reason
        assert "the family ordinal is 02" in note.reason
        assert note.executed is True
        assert note.executed_by == "project-manager"
        assert note.agent_id == "project-manager"
        # the body did NOT change — the digest proves it
        assert note.executed_body_sha256 == content_hash(row.body)
        # the FULL reason rides judge_explanation (the 200-char column
        # truncates only ``reason``)
        assert note.judge_explanation == "the family ordinal is 02, not 01"

    def test_the_old_slug_is_free_for_reuse(self, svc: POKService) -> None:
        row = _write(svc, "release-01-a", "v1 fact")
        svc.reslug(PROJECT, "release-01-a", "release-02-b", "renumber", agent_id="leader")
        fresh = _write(svc, "release-01-a", "a completely fresh fact")
        # a NEW row, a NEW lineage — not a revival of the renamed one
        assert fresh.id != row.id
        assert fresh.status == "active"
        assert svc._repo.lineage(row.id) == [svc._repo.get(row.id)]
        assert [r.id for r in svc._repo.lineage(fresh.id)] == [fresh.id]

    def test_the_slug_is_visible_through_pok_query(self, svc: POKService) -> None:
        _write(svc, "guard-01-a", "the guard invariant")
        svc.reslug(PROJECT, "guard-01-a", "guard-02-b", "renumber", agent_id="leader")
        out = svc.query(project_id=PROJECT, query="guard", agent_id="developer")
        assert [e.slug for e in out.entries] == ["guard-02-b"]


# ── lineage: the whole chain moves ───────────────────────────────────────


class TestLineageMovesWhole:
    def test_a_superseded_chain_is_renamed_with_its_head(
        self, svc: POKService
    ) -> None:
        v1 = _write(svc, "stage-01-a", "v1 body")
        v2 = svc.upsert(
            project_id=PROJECT,
            slug="stage-01-a",
            body="v2 body",
            reason="the invariant",
            agent_id="developer",
        )
        assert v2.action == "superseded"
        svc.reslug(PROJECT, "stage-01-a", "stage-02-b", "renumber", agent_id="leader")
        head = svc._repo.get(v2.entry.id)
        ancestor = svc._repo.get(v1.id)
        assert head.slug == ancestor.slug == "stage-02-b"
        # the lineage wire is untouched and the chain still walks
        assert ancestor.status == "superseded"
        assert ancestor.superseded_by_id == head.id
        assert [r.id for r in svc._repo.lineage(head.id)] == [v1.id, head.id]
        # the OLD slug is released COMPLETELY (ancestors moved too)
        assert svc._repo.resolve_slug_row(PROJECT, "stage-01-a", scope="owner") is None

    def test_a_supersede_after_the_rename_lands_on_the_new_slug(
        self, svc: POKService
    ) -> None:
        _write(svc, "pack-01-a", "v1 body")
        svc.reslug(PROJECT, "pack-01-a", "pack-02-b", "renumber", agent_id="leader")
        out = svc.upsert(
            project_id=PROJECT,
            slug="pack-02-b",
            body="v2 body",
            reason="the invariant",
            agent_id="developer",
        )
        assert out.action == "superseded"
        assert out.entry.slug == "pack-02-b"
        assert svc._repo.resolve_slug_row(PROJECT, "pack-01-a", scope="owner") is None


# ── refusals ─────────────────────────────────────────────────────────────


class TestRefusals:
    def test_non_curator_refused(self, svc: POKService) -> None:
        _write(svc, "rogue-01-a")
        for agent in ("developer", "worker", "ari", ""):
            with pytest.raises(POKError) as ei:
                svc.reslug(PROJECT, "rogue-01-a", "rogue-02-b", "renumber", agent_id=agent)
            assert ei.value.code == "pok_curator_required"
        # the row did NOT move
        assert svc._repo.resolve_slug_row(PROJECT, "rogue-01-a", scope="active") is not None

    @pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
    def test_blank_reason_refused(self, svc: POKService, blank: str) -> None:
        _write(svc, "review-01-a")
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "review-01-a", "review-02-b", blank, agent_id="leader")
        assert ei.value.code == "pok_reason_required"
        assert svc._repo.resolve_slug_row(PROJECT, "review-01-a", scope="active") is not None

    @pytest.mark.parametrize("bad", ["Bad-Slug", "has space", "has_underscore", "", "  "])
    def test_grammar_refused(self, svc: POKService, bad: str) -> None:
        _write(svc, "gc-gate-01-a")
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "gc-gate-01-a", bad, "renumber", agent_id="leader")
        assert ei.value.code == "pok_slug_invalid"

    def test_oversize_refused(self, svc: POKService) -> None:
        _write(svc, "regate-01-a")
        too_long = "x" * (POK_SLUG_MAX_CHARS + 1)
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "regate-01-a", too_long, "renumber", agent_id="leader")
        assert ei.value.code == "pok_slug_oversize"
        assert str(POK_SLUG_MAX_CHARS) in ei.value.message

    def test_new_equals_old_is_a_typed_noop(self, svc: POKService) -> None:
        _write(svc, "sonic-01-a")
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "sonic-01-a", "sonic-01-a", "renumber", agent_id="leader")
        assert ei.value.code == "pok_reslug_noop"

    def test_unknown_old_slug_is_not_found(self, svc: POKService) -> None:
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "never-existed", "whatever", "renumber", agent_id="leader")
        assert ei.value.code == "pok_not_found"

    def test_archived_old_slug_refused_naming_the_status(
        self, svc: POKService
    ) -> None:
        _write(svc, "mutation-01-a")
        svc.curate(
            project_id=PROJECT, slug="mutation-01-a", agent_id="leader", archived=True
        )
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "mutation-01-a", "mutation-02-b", "renumber", agent_id="leader")
        err = ei.value
        assert err.code == "pok_reslug_not_active"
        assert err.details["status"] == "archived"
        assert "archived" in err.message

    def test_superseded_old_slug_refused_naming_the_status(
        self, svc: POKService
    ) -> None:
        # A dead ancestor is only the OWNER when no active/archived row
        # carries the slug — seeded directly to reach that shape.
        svc._repo.insert(
            ProjectOperatingKnowledge(
                project_id=PROJECT,
                slug="skill-01-orphan",
                body="orphan head",
                content_sha256=content_hash("orphan head"),
                created_by_agent="developer",
                status="superseded",
            )
        )
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "skill-01-orphan", "skill-02-x", "renumber", agent_id="leader")
        err = ei.value
        assert err.code == "pok_reslug_not_active"
        assert err.details["status"] == "superseded"

    def test_active_collision_refused_naming_the_slug(
        self, svc: POKService
    ) -> None:
        _write(svc, "skillab-01-a")
        _write(svc, "skillab-02-b")
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "skillab-01-a", "skillab-02-b", "renumber", agent_id="leader")
        err = ei.value
        assert err.code == "pok_slug_collision"
        assert err.details["new_slug"] == "skillab-02-b"
        assert err.details["colliding_slug"] == "skillab-02-b"
        assert err.details["colliding_status"] == "active"
        assert "skillab-02-b" in err.message
        # neither row moved
        assert svc._repo.resolve_slug_row(PROJECT, "skillab-01-a", scope="active") is not None

    def test_collision_against_an_archived_row_also_refused(
        self, svc: POKService
    ) -> None:
        """DOCUMENTED POLICY: the rename refuses when ANY row — active,
        archived or superseded — carries the new slug, because the owner
        precedence would make the slug ambiguous."""
        _write(svc, "over-cap-01-a")
        _write(svc, "over-cap-02-b")
        svc.curate(
            project_id=PROJECT, slug="over-cap-02-b", agent_id="leader", archived=True
        )
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "over-cap-01-a", "over-cap-02-b", "renumber", agent_id="leader")
        err = ei.value
        assert err.code == "pok_slug_collision"
        assert err.details["colliding_status"] == "archived"

    def test_default_project_refused(self, svc: POKService) -> None:
        with pytest.raises(POKError) as ei:
            svc.reslug(
                "whatever",
                "a",
                "b",
                "renumber",
                agent_id="leader",
                project_name="__system_default__",
            )
        assert ei.value.code == "pok_default_project"


# ── the old-slug pointer ─────────────────────────────────────────────────


class TestOldSlugPointer:
    def test_curate_on_the_old_slug_names_the_new_one(
        self, svc: POKService
    ) -> None:
        _write(svc, "group-chat-01-a")
        svc.reslug(PROJECT, "group-chat-01-a", "group-chat-02-b", "renumber", agent_id="leader")
        with pytest.raises(POKError) as ei:
            svc.curate(
                project_id=PROJECT, slug="group-chat-01-a", agent_id="leader", pinned=True
            )
        err = ei.value
        assert err.code == "pok_slug_renamed"
        assert err.details["old_slug"] == "group-chat-01-a"
        assert err.details["new_slug"] == "group-chat-02-b"
        assert "group-chat-02-b" in err.message

    def test_reslug_on_the_old_slug_names_the_new_one(
        self, svc: POKService
    ) -> None:
        _write(svc, "prompt-01-a")
        svc.reslug(PROJECT, "prompt-01-a", "prompt-02-b", "renumber", agent_id="leader")
        with pytest.raises(POKError) as ei:
            svc.reslug(PROJECT, "prompt-01-a", "prompt-03-c", "renumber", agent_id="leader")
        assert ei.value.code == "pok_slug_renamed"
        assert ei.value.details["new_slug"] == "prompt-02-b"

    def test_a_rename_chain_is_followed_to_the_live_slug(
        self, svc: POKService
    ) -> None:
        _write(svc, "packs-01-a")
        svc.reslug(PROJECT, "packs-01-a", "packs-02-b", "renumber", agent_id="leader")
        svc.reslug(PROJECT, "packs-02-b", "packs-03-c", "renumber again", agent_id="leader")
        with pytest.raises(POKError) as ei:
            svc.curate(
                project_id=PROJECT, slug="packs-01-a", agent_id="leader", pinned=True
            )
        assert ei.value.code == "pok_slug_renamed"
        assert ei.value.details["new_slug"] == "packs-03-c"

    def test_not_found_fallback_survives_for_a_never_used_slug(
        self, svc: POKService
    ) -> None:
        _write(svc, "worktree-01-a")
        svc.reslug(PROJECT, "worktree-01-a", "worktree-02-b", "renumber", agent_id="leader")
        with pytest.raises(POKError) as ei:
            svc.curate(
                project_id=PROJECT, slug="worktree-09-never", agent_id="leader", pinned=True
            )
        assert ei.value.code == "pok_not_found"


# ── family admission ─────────────────────────────────────────────────────


class TestFamilyAdmission:
    def _seed_family(self, svc: POKService, family: str, n: int) -> list[str]:
        slugs = [f"{family}-{i + 1:02d}-m" for i in range(n)]
        for i, slug in enumerate(slugs):
            svc.upsert(
                project_id=PROJECT,
                slug=slug,
                body=f"member {i}",
                reason="the invariant",
                agent_id="developer",
            )
        return slugs

    def test_rename_into_a_full_family_refused_naming_bound_and_members(
        self, svc: POKService
    ) -> None:
        members = self._seed_family(svc, "guard-inv", POK_FAMILY_MAX)
        _write(svc, "git-01-a", "the git invariant")
        with pytest.raises(POKError) as ei:
            svc.reslug(
                PROJECT,
                "git-01-a",
                f"guard-inv-{POK_FAMILY_MAX + 1:02d}-m",
                "fold into the guard family",
                agent_id="leader",
            )
        err = ei.value
        assert err.code == "pok_family_full"
        assert err.details["family"] == "guard-inv"
        assert err.details["active_count"] == POK_FAMILY_MAX
        assert err.details["members"] == members
        assert err.details["operation"] == "reslug"
        assert err.details["renamed_from"] == "git-01-a"
        assert f"the bound is {POK_FAMILY_MAX}" in err.message
        assert "renamed row in this full family" in err.message
        for slug in members:
            assert slug in err.message
        # nothing moved
        assert svc._repo.resolve_slug_row(PROJECT, "git-01-a", scope="active") is not None

    def test_rename_into_a_family_with_room_admitted(
        self, svc: POKService
    ) -> None:
        self._seed_family(svc, "guard-inv", POK_FAMILY_MAX - 1)
        _write(svc, "git-01-a", "the git invariant")
        renamed = svc.reslug(
            PROJECT,
            "git-01-a",
            f"guard-inv-{POK_FAMILY_MAX:02d}-m",
            "fold into the guard family",
            agent_id="leader",
        )
        assert renamed.slug == f"guard-inv-{POK_FAMILY_MAX:02d}-m"
        assert svc._repo.count_active_in_family(PROJECT, "guard-inv") == POK_FAMILY_MAX

    def test_a_same_family_rename_is_allowed_at_the_bound(
        self, svc: POKService
    ) -> None:
        members = self._seed_family(svc, "guard-inv", POK_FAMILY_MAX)
        renamed = svc.reslug(
            PROJECT,
            members[0],
            "guard-inv-99-z",
            "re-tail the member",
            agent_id="leader",
        )
        assert renamed.slug == "guard-inv-99-z"
        assert svc._repo.count_active_in_family(PROJECT, "guard-inv") == POK_FAMILY_MAX
