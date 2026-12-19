"""Critical-notes lifecycle tools — Phase 1 (critical-notes-retrieval).

Covers the Phase-1 tool-layer contracts against a REAL SQLite repository
(file-backed, repo conventions — never StaticPool):

- ``project_cn_pin``: core cap-8 REJECT naming demotion candidates
  (reject-don't-evict, D2); pin/unpin stamps audit + review clock;
  superseded rows refuse to join the core tier.
- ``project_cn_supersede``: guards — old==new rejected; a SUPERSEDED row
  cannot supersede; both ids same-project; success bumps
  ``last_reviewed_at``.
- ``project_cn_remove`` cascade semantics (N6): default REFUSE when
  another row's ``superseded_by_id`` targets the entry; ``cascade=True``
  removes the target AND nullifies the pointers, returning the pointing
  rows to ACTIVE, with every re-activated id named in the response.
- R20 collision scope: superseded rows are invisible to the
  near-duplicate scan; a verbatim re-add after supersede inserts fresh.
- Reference bound dual enforcement + precedence: write-side REJECT is
  authoritative (>500 rejected); detail_ref accepted unbounded.
- ``project_cn_list`` maintenance marks: strike-through display for
  superseded rows, stale marks + proposal-only archive candidates;
  order stays created_at DESC.
- Pin suggestion (D2): a priority=critical write suggests pinning,
  never auto-pins.
- Config install hooks: install/reset of core_cap / reference_max /
  stale_days module state.
"""

# WHY this file stays one 1000+-line module: it is ONE cohesive
# subsystem's lifecycle suite — the critical-notes TOOL layer end to end
# (add / pin / supersede / remove / list + the ACTIVE-only cap
# semantics) against a real file-backed repository. The legs share one
# fixture shape and one ACTIVE-vs-TOMBSTONE contract, and the cap
# census they pin (ACTIVE rows hold a slot, a tombstone does not) is
# only legible when the whole arc sits in one file. Splitting it would
# scatter that census pin across several modules and make the cap
# semantics unreadable.

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel

import daemon.repositories.project.models  # noqa: F401  (table registration)
from daemon.repositories.project.repository import SQLModelProjectRepository
from daemon.tools.critical_notes import (
    create_critical_notes_tools,
    install_critical_notes_config,
    _find_near_duplicate_entry,
    _MAX_ENTRIES,
)
from tests.helpers.critical_notes_fixtures import (
    make_note,
    reset_module_state,
)


# ─── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def engine(tmp_path):
    """File-backed SQLite engine (NullPool + WAL + busy_timeout)."""
    db_path = tmp_path / "cn-lifecycle.sqlite"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )

    @event.listens_for(eng, "connect")
    def _configure_sqlite(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()

    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture
def repo(engine):
    return SQLModelProjectRepository(engine)


@pytest.fixture
def project_id(repo):
    project = repo.create(name="cn-lifecycle-project")
    return project.project_id


@pytest.fixture
def tools(repo):
    return {
        t.name: t
        for t in create_critical_notes_tools(
            repo, current_instance_id="leader-instance", agent_id="leader"
        )
    }


# Note: the module-state reset autouse fixture (``reset_module_state``)
# is inherited from tests.helpers.critical_notes_fixtures — it
# replaces the local copy that previously lived here. The render-side
# knobs that file did not touch are still safe because resetting both
# sides is a no-op when the other side is already at defaults.


@pytest.fixture
def seeded(repo, project_id):
    """A small deterministic store: old note superseded by new note."""
    old = repo.add_critical_note(
        project_id,
        source_agent="leader",
        category="decision",
        priority="high",
        summary="Deploy via launcher script X",
    )
    new = repo.add_critical_note(
        project_id,
        source_agent="leader",
        category="decision",
        priority="high",
        summary="Deploy via launcher script Y",
    )
    repo.supersede_critical_note(project_id, old.id, new.id)
    return {"old": old, "new": new}


# ─── Pin: cap-8 REJECT + demotion candidates (D2) ────────────────────────────


class TestProjectCnPin:
    def test_pin_sets_state_audit_and_review_clock(self, tools, repo, project_id, seeded):
        note = seeded["new"]
        result = tools["project_cn_pin"].invoke(
            {"project_id": project_id, "entry_id": note.id, "pinned": True}
        )
        assert result["pinned"] is True
        assert result["pinned_at"] is not None
        assert result["pinned_by"] == "leader"
        # Any leader write refreshes the review clock.
        assert result["last_reviewed_at"] is not None

    def test_unpin_refreshes_review_clock_keeps_audit(self, tools, repo, project_id, seeded):
        note = seeded["new"]
        tools["project_cn_pin"].invoke(
            {"project_id": project_id, "entry_id": note.id, "pinned": True}
        )
        result = tools["project_cn_pin"].invoke(
            {"project_id": project_id, "entry_id": note.id, "pinned": False}
        )
        assert result["pinned"] is False
        # Audit columns keep the LAST pin as history.
        assert result["pinned_at"] is not None
        assert result["pinned_by"] == "leader"

    def test_cap_8_reject_names_demotion_candidates_and_changes_nothing(
        self, tools, repo, project_id
    ):
        # Seed exactly core_cap (8) pinned notes.
        notes = []
        for i in range(8):
            n = repo.add_critical_note(
                project_id,
                source_agent="leader",
                category="pattern",
                priority="high",
                summary=f"Pin discipline contract number {i} unique",
            )
            repo.pin_critical_note(project_id, n.id, pinned=True, pinned_by="leader")
            notes.append(n)
        ninth = repo.add_critical_note(
            project_id,
            source_agent="leader",
            category="pattern",
            priority="high",
            summary="The ninth pinned candidate note unique",
        )
        result = tools["project_cn_pin"].invoke(
            {"project_id": project_id, "entry_id": ninth.id, "pinned": True}
        )
        assert "error" in result
        assert "cap of 8" in result["error"]
        # Demotion candidates are NAMED with actionable ids.
        assert "project_cn_pin(entry_id=" in result["error"]
        for n in notes[:3]:
            assert n.id in result["error"]
        # Reject-don't-evict: nothing changed.
        assert repo.count_pinned_critical_notes(project_id) == 8
        assert repo.get_critical_note(project_id, ninth.id).pinned is False

    def test_repinnning_an_already_pinned_row_does_not_hit_cap(
        self, tools, repo, project_id
    ):
        n = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="medium",
            summary="Already pinned row unique",
        )
        repo.pin_critical_note(project_id, n.id, pinned=True, pinned_by="leader")
        result = tools["project_cn_pin"].invoke(
            {"project_id": project_id, "entry_id": n.id, "pinned": True}
        )
        assert "error" not in result
        assert result["pinned"] is True

    def test_superseded_row_cannot_join_core_tier(self, tools, project_id, seeded):
        result = tools["project_cn_pin"].invoke(
            {"project_id": project_id, "entry_id": seeded["old"].id, "pinned": True}
        )
        assert "error" in result
        assert "SUPERSEDED" in result["error"]

    def test_cap_counts_only_active_pins_not_superseded_ones(
        self, tools, repo, project_id, seeded
    ):
        # The superseded "old" row is pinned in storage (legacy state) —
        # the derived core tier must not count it. "new" is the only
        # PINNED + ACTIVE row.
        repo.pin_critical_note(project_id, seeded["old"].id, pinned=True, pinned_by="leader")
        repo.pin_critical_note(project_id, seeded["new"].id, pinned=True, pinned_by="leader")
        assert repo.count_pinned_critical_notes(project_id) == 1  # only "new"


# ─── Supersede guards (§4.4 #24) ─────────────────────────────────────────────


class TestProjectCnSupersede:
    def test_success_sets_pointer_and_bumps_review_clock(self, tools, repo, project_id):
        from sqlmodel import Session
        a = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="high",
            summary="First version of the contract",
        )
        b = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="high",
            summary="Second version of the contract",
        )
        # Force an old review clock on `a` to observe the bump.
        stale_clock = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
        with Session(repo.engine) as session:
            row = session.get(type(a), a.id)
            row.last_reviewed_at = stale_clock
            session.commit()
        result = tools["project_cn_supersede"].invoke(
            {"project_id": project_id, "old_id": a.id, "new_id": b.id}
        )
        assert "error" not in result
        assert result["superseded_by_id"] == b.id
        assert result["last_reviewed_at"] > stale_clock

    def test_rejects_old_equals_new(self, tools, repo, project_id, seeded):
        result = tools["project_cn_supersede"].invoke(
            {"project_id": project_id, "old_id": seeded["new"].id, "new_id": seeded["new"].id}
        )
        assert "error" in result
        assert "cannot supersede itself" in result["error"]

    def test_superseded_row_cannot_act_as_superseder(self, tools, repo, project_id, seeded):
        c = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="high",
            summary="Third version of the contract",
        )
        # old (already superseded by new) cannot supersede c.
        result = tools["project_cn_supersede"].invoke(
            {"project_id": project_id, "old_id": seeded["old"].id, "new_id": c.id}
        )
        assert "error" in result
        assert "cannot supersede another" in result["error"]

    def test_2_cycle_supersede_refused_new_is_already_superseded(
        self, tools, repo, project_id
    ):
        # ``supersede(A, B)`` then ``supersede(B, A)`` would succeed
        # without Guard 4 (R21): both rows point at each other and the
        # lineage graph loses partial-order. Guard 4 closes the cycle
        # by rejecting when ``new.superseded_by_id is not None``.
        a = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="high",
            summary="Cycle probe note A",
        )
        b = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="high",
            summary="Cycle probe note B",
        )
        # Step 1: A → B (legal: both ACTIVE).
        first = tools["project_cn_supersede"].invoke(
            {"project_id": project_id, "old_id": a.id, "new_id": b.id}
        )
        assert "error" not in first
        # Step 2: B → A MUST be refused (B is now superseded → cannot be
        # the superseder for the cycle-closing reverse direction).
        reverse = tools["project_cn_supersede"].invoke(
            {"project_id": project_id, "old_id": b.id, "new_id": a.id}
        )
        assert "error" in reverse
        assert "2-cycle" in reverse["error"]
        # Neither row gained the cycle pointer — A still points at B
        # (from step 1), B's pointer stays None (it was the superseder,
        # never the supersedee).
        assert repo.get_critical_note(project_id, a.id).superseded_by_id == b.id
        assert repo.get_critical_note(project_id, b.id).superseded_by_id is None

    def test_rejects_cross_project_ids(self, tools, repo, project_id):
        """W9: cross-project REAL ids refuse with no hint and no leak.

        Seeds a REAL note in project B, then calls remove/pin/supersede
        scoped to project A with B's REAL id. Each refuses; the error
        carries NO near-match hint (resolution is project-scoped, so B's
        id can never be suggested as a candidate); B's id appears only
        as the requested-id echo in the message (exactly once — never
        re-surfaced as a hint candidate); B's row is untouched.
        """
        other = repo.create(name="cn-other-project")
        a = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="high",
            summary="Note in the first project",
        )
        b = repo.add_critical_note(
            other.project_id, source_agent="l", category="risk", priority="high",
            summary="Note in the second project",
        )

        # REMOVE scoped to A with B's real id.
        res_remove = tools["project_cn_remove"].invoke(
            {"project_id": project_id, "entry_id": b.id}
        )
        assert "error" in res_remove
        assert "Near-match(es):" not in res_remove["error"]
        assert res_remove["error"].count(b.id) == 1  # echo only, never a hint

        # PIN scoped to A with B's real id.
        res_pin = tools["project_cn_pin"].invoke(
            {"project_id": project_id, "entry_id": b.id, "pinned": True}
        )
        assert "error" in res_pin
        assert "Near-match(es):" not in res_pin["error"]
        assert res_pin["error"].count(b.id) == 1

        # SUPERSEDE scoped to A: old = A's real note, new = B's real id.
        res_sup = tools["project_cn_supersede"].invoke(
            {"project_id": project_id, "old_id": a.id, "new_id": b.id}
        )
        assert "error" in res_sup
        assert "Near-match(es):" not in res_sup["error"]
        assert res_sup["error"].count(b.id) == 1

        # No pointer written; both rows untouched in their projects.
        assert repo.get_critical_note(project_id, a.id).superseded_by_id is None
        b_row = repo.get_critical_note(other.project_id, b.id)
        assert b_row is not None
        assert b_row.superseded_by_id is None
        assert b_row.pinned is False
        assert repo.get_critical_note(other.project_id, b.id).summary == (
            "Note in the second project"
        )
        assert repo.count_critical_notes(other.project_id) == 1


# ─── Remove cascade (N6 exact semantics) ─────────────────────────────────────


class TestProjectCnRemoveCascade:
    def test_default_refuses_when_pointed_at(self, tools, repo, project_id, seeded):
        result = tools["project_cn_remove"].invoke(
            {"project_id": project_id, "entry_id": seeded["new"].id}
        )
        assert "error" in result
        assert "cascade=true" in result["error"]
        assert seeded["old"].id in result["error"]  # pointing row named
        # Nothing was removed.
        assert repo.get_critical_note(project_id, seeded["new"].id) is not None

    def test_cascade_removes_target_and_reactivates_pointing_rows(
        self, tools, repo, project_id, seeded
    ):
        result = tools["project_cn_remove"].invoke(
            {"project_id": project_id, "entry_id": seeded["new"].id, "cascade": True}
        )
        assert result["removed"] is True
        assert result["cascade"] is True
        assert result["reactivated"] == [seeded["old"].id]
        # Target gone; pointing row back to ACTIVE.
        assert repo.get_critical_note(project_id, seeded["new"].id) is None
        old_row = repo.get_critical_note(project_id, seeded["old"].id)
        assert old_row.superseded_by_id is None

    def test_cascade_names_multiple_reactivated_rows(self, tools, repo, project_id, seeded):
        third = repo.add_critical_note(
            project_id, source_agent="l", category="decision", priority="high",
            summary="Also superseded by the new note",
        )
        repo.supersede_critical_note(project_id, third.id, seeded["new"].id)
        result = tools["project_cn_remove"].invoke(
            {"project_id": project_id, "entry_id": seeded["new"].id, "cascade": True}
        )
        assert sorted(result["reactivated"]) == sorted([seeded["old"].id, third.id])

    def test_plain_remove_unrelated_entry_unaffected(self, tools, repo, project_id, seeded):
        loner = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="medium",
            summary="Loner note with no lineage",
        )
        result = tools["project_cn_remove"].invoke(
            {"project_id": project_id, "entry_id": loner.id}
        )
        assert result["removed"] is True
        assert result["cascade"] is False
        assert result["reactivated"] == []


# ─── R20 collision scope ─────────────────────────────────────────────────────


class TestCollisionScopeExcludesSuperseded:
    def test_superseded_rows_invisible_to_scan(self, repo, project_id, seeded):
        # Re-adding the SUPERSEDED row's summary verbatim must NOT
        # collide — superseded rows are invisible to the scan (R20).
        old = repo.get_critical_note(project_id, seeded["old"].id)
        assert old.superseded_by_id is not None
        assert _find_near_duplicate_entry([old], old.summary) is None

    def test_active_rows_still_collide_byte_identical_semantics(self, seeded):
        assert (
            _find_near_duplicate_entry([seeded["new"]], "deploy via   launcher script Y ")
            is not None
        )

    def test_verbatim_readd_after_supersede_inserts_fresh(
        self, tools, repo, project_id, seeded
    ):
        add = tools["project_cn_add"]
        result = add.invoke({
            "project_id": project_id,
            "category": "decision",
            "priority": "high",
            "summary": "Deploy via launcher script X",  # == superseded row
        })
        assert "error" not in result
        assert result["id"] != seeded["old"].id
        assert result["superseded_by_id"] is None


# ─── Reference bound: dual enforcement + precedence ──────────────────────────


class TestReferenceBound:
    def test_write_reject_over_500_is_authoritative(self, tools, project_id):
        result = make_note(
            tools,
            project_id=project_id,
            category="convention",
            priority="high",
            summary="Reference bound probe",
            reference="x" * 501,
        )
        assert "error" in result
        assert "500" in result["error"]
        assert "detail_ref" in result["error"]  # points at the right fix

    def test_write_at_500_accepted(self, tools, repo, project_id):
        result = make_note(
            tools,
            project_id=project_id,
            category="convention",
            priority="high",
            summary="Reference bound edge probe",
            reference="x" * 500,
        )
        assert "error" not in result
        assert len(result["reference"]) == 500

    def test_detail_ref_accepted_unbounded_and_read_via_list(
        self, tools, repo, project_id
    ):
        big_detail = "d" * 5000
        result = make_note(
            tools,
            project_id=project_id,
            category="convention",
            priority="high",
            summary="Detail overflow probe",
            detail_ref=big_detail,
        )
        assert "error" not in result
        assert result["detail_ref"] == big_detail
        listed = tools["project_cn_list"].invoke({"project_id": project_id})
        match = [e for e in listed["entries"] if e["id"] == result["id"]]
        assert match and match[0]["detail_ref"] == big_detail

    def test_reference_max_knob_is_installable(self, tools, project_id):
        install_critical_notes_config(reference_max=10)
        result = make_note(
            tools,
            project_id=project_id,
            category="convention",
            priority="high",
            summary="Tunable bound probe",
            reference="x" * 11,
        )
        assert "error" in result
        assert "10" in result["error"]


# ─── List surface: R19 maintenance marks + housekeeping ──────────────────────


class TestProjectCnListMarks:
    def test_superseded_strike_through_and_stale_mark_in_list_only(
        self, tools, repo, project_id, seeded
    ):
        # Make the active row ancient so it goes stale.
        ancient = repo.get_critical_note(project_id, seeded["new"].id)
        ancient_ts = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
        ancient.last_reviewed_at = ancient_ts
        repo.engine  # engine alive; commit via a fresh session
        from sqlmodel import Session
        with Session(repo.engine) as session:
            row = session.get(type(ancient), ancient.id)
            row.last_reviewed_at = ancient_ts
            session.commit()

        listed = tools["project_cn_list"].invoke({"project_id": project_id})
        by_id = {e["id"]: e for e in listed["entries"]}

        old_entry = by_id[seeded["old"].id]
        assert old_entry["superseded"] is True
        assert old_entry["display_summary"].startswith("~~")
        assert f"✅ superseded by {seeded['new'].id}" in old_entry["display_summary"]
        # Superseded rows are never marked stale (staleness is for
        # ACTIVE rows — the row is already retired).
        assert old_entry["stale"] is False

        new_entry = by_id[seeded["new"].id]
        assert new_entry["stale"] is True
        assert "⚠️ last reviewed" in new_entry["display_summary"]
        assert new_entry["days_since_review"] >= 120

    def test_housekeeping_archive_candidates_proposal_only(
        self, tools, repo, project_id, seeded
    ):
        ancient_ts = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
        from sqlmodel import Session
        with Session(repo.engine) as session:
            row = session.get(type(seeded["new"]), seeded["new"].id)
            row.last_reviewed_at = ancient_ts
            session.commit()

        listed = tools["project_cn_list"].invoke({"project_id": project_id})
        hk = listed["housekeeping"]
        assert hk["proposal_only"] is True
        assert hk["stale_days"] == 90
        ids = [c["id"] for c in hk["archive_candidates"]]
        assert seeded["new"].id in ids
        assert seeded["old"].id not in ids  # superseded rows are not candidates
        # Never auto-applied: the candidate row still exists untouched.
        assert repo.get_critical_note(project_id, seeded["new"].id) is not None

    def test_list_order_stays_created_at_desc(self, tools, repo, project_id):
        first = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="medium",
            summary="Earliest note in the store",
        )
        second = repo.add_critical_note(
            project_id, source_agent="l", category="risk", priority="critical",
            summary="Later note in the store",
        )
        listed = tools["project_cn_list"].invoke({"project_id": project_id})
        ids = [e["id"] for e in listed["entries"]]
        # created_at DESC — the injected-block R19 ordering does NOT
        # leak into the tool surface.
        assert ids.index(second.id) < ids.index(first.id)


# ─── Pin suggestion (D2) ─────────────────────────────────────────────────────


class TestPinSuggestion:
    def test_critical_write_suggests_never_auto_pins(self, tools, repo, project_id):
        result = make_note(
            tools,
            project_id=project_id,
            category="risk",
            priority="critical",
            summary="Suggestion probe for critical writes",
        )
        assert "error" not in result
        assert result["pinned"] is False  # never auto-pinned
        assert "pin_suggestion" in result
        assert result["id"] in result["pin_suggestion"]

    def test_non_critical_write_carries_no_suggestion(self, tools, repo, project_id):
        result = make_note(
            tools,
            project_id=project_id,
            category="risk",
            priority="high",
            summary="Suggestion probe for high writes",
        )
        assert "error" not in result
        assert "pin_suggestion" not in result


# ─── Review-conditions: tz-naive guard, update-path suggestion, None-preserve ──


class TestReviewConditions:
    def test_days_since_accepts_naive_iso_string(self, tools, repo, project_id):
        """Regression: a parseable ISO string WITHOUT tz offset must NOT
        crash ``_days_since`` (the bug class crashes ``project_cn_list``
        entirely). The fix coerces naive→UTC inside ``_parse_iso_ts``;
        this test pins that path with a real row + a tz-less override
        of ``last_reviewed_at`` via a raw SQL UPDATE.
        """
        from sqlmodel import Session

        added = make_note(
            tools,
            project_id=project_id,
            category="risk",
            priority="medium",
            summary="Naive-ts list-render probe",
        )
        assert "error" not in added

        # Overwrite last_reviewed_at with a tz-less ISO string. The
        # earlier defect was that ``datetime.fromisoformat("...")``
        # returns a naive datetime, and ``datetime.now(timezone.utc) -
        # naive_dt`` raises ``TypeError``. The guard coerces naive→UTC.
        from daemon.repositories.project.models import CriticalNoteModel
        naive_ts = (datetime.now(timezone.utc) - timedelta(days=30)).replace(
            tzinfo=None
        ).isoformat()
        with Session(repo.engine) as session:
            row = session.get(CriticalNoteModel, added["id"])
            row.last_reviewed_at = naive_ts
            session.commit()

        # Must NOT raise; the row renders cleanly without STALE (30d < 90d).
        listed = tools["project_cn_list"].invoke({"project_id": project_id})
        match = [e for e in listed["entries"] if e["id"] == added["id"]]
        assert match, "the added row should appear in the list"
        entry = match[0]
        assert entry["stale"] is False  # 30d < stale_days=90
        assert entry["days_since_review"] is not None
        assert 25 <= entry["days_since_review"] <= 35

    def test_detail_ref_none_on_update_preserves_existing(self, tools, repo, project_id):
        """One-line asymmetry pin: passing ``detail_ref=None`` on the
        update path means "not touched", not "cleared". The repo's
        ``_ALLOWED_UPDATES`` skip-when-None guard (``value is not None``
        filter on the updatable-field allowlist) implements this — pin
        behavior here.
        """
        original_detail = "long context block, never clear me"
        added = make_note(
            tools,
            project_id=project_id,
            category="risk",
            priority="medium",
            summary="Detail-preserve probe",
            detail_ref=original_detail,
        )
        assert "error" not in added
        assert added["detail_ref"] == original_detail

        # Update WITHOUT passing detail_ref (defaults to None → repo skip).
        result = make_note(
            tools,
            project_id=project_id,
            entry_id=added["id"],
            category="risk",
            priority="medium",
            summary="Detail-preserve probe (updated)",
        )
        assert "error" not in result
        assert result["detail_ref"] == original_detail  # NOT cleared

    def test_pin_suggestion_fires_on_update_to_critical(self, tools, repo, project_id):
        """One-line pin-suggestion pin: a priority escalation to
        ``critical`` on the UPDATE path (not just the add path) must
        surface the suggestion field — curation is still the leader's
        explicit call; the suggestion is in-band nudging, never auto-pin.
        """
        added = make_note(
            tools,
            project_id=project_id,
            category="risk",
            priority="medium",
            summary="Escalate-to-critical probe",
        )
        assert "error" not in added
        assert "pin_suggestion" not in added  # medium → no suggestion on add

        result = make_note(
            tools,
            project_id=project_id,
            entry_id=added["id"],
            category="risk",
            priority="critical",  # escalate
            summary="Escalate-to-critical probe",
        )
        assert "error" not in result
        assert result["priority"] == "critical"
        assert "pin_suggestion" in result
        assert result["id"] in result["pin_suggestion"]


# ─── FIX-1 deliverable: project_cn_backfill_embeddings (§5.4(a)) ─────────


class TestProjectCnBackfillEmbeddings:
    """The one-shot embeddings backfill verb — leader-only maintenance.

    Exercised through the tool closure against the REAL repository;
    the embed call is stubbed at the
    ``daemon.services.critical_notes_embedding`` module boundary so
    the test stays synchronous and deterministic.
    """

    @staticmethod
    def _stub_embed(monkeypatch, *, vector=(0.1, 0.2, 0.3)):
        import daemon.services.critical_notes_embedding as emb_mod

        async def _fake_embed(text, **kwargs):
            return list(vector)

        monkeypatch.setattr(emb_mod, "embed_critical_note_text", _fake_embed)

    def test_happy_path_summary_line_shape_and_persistence(
        self, tools, repo, project_id, monkeypatch
    ):
        make_note(tools, project_id=project_id, summary="backfill alpha")
        make_note(tools, project_id=project_id, summary="backfill beta")
        self._stub_embed(monkeypatch)

        # batch_size=1 forces multiple listing rounds — pins the
        # batch-walker loop, not just a single batch.
        result = tools["project_cn_backfill_embeddings"].invoke(
            {"project_id": project_id, "batch_size": 1}
        )

        assert isinstance(result, str)
        assert result == (
            "[CriticalNotes:backfill] minted=2 skipped=0 failed=0 "
            f"total=2 project={project_id}"
        )
        for note in repo.list_critical_notes(project_id):
            row = repo.get_critical_note_embedding(note.id)
            assert row is not None
            assert list(row.embedding) == [0.1, 0.2, 0.3]

    def test_idempotent_second_call_mints_zero(
        self, tools, repo, project_id, monkeypatch
    ):
        make_note(tools, project_id=project_id, summary="backfill once")
        self._stub_embed(monkeypatch)

        first = tools["project_cn_backfill_embeddings"].invoke(
            {"project_id": project_id}
        )
        assert "minted=1" in first

        second = tools["project_cn_backfill_embeddings"].invoke(
            {"project_id": project_id}
        )
        assert "minted=0 skipped=0 failed=0 total=0" in second

    def test_unknown_project_refused_like_sibling_verbs(
        self, tools, project_id, monkeypatch
    ):
        self._stub_embed(monkeypatch)
        result = tools["project_cn_backfill_embeddings"].invoke(
            {"project_id": "no-such-project"}
        )
        assert result == "Project 'no-such-project' not found"

    def test_verb_is_registered_and_factory_exposes_it(self, repo):
        from daemon.tools._tool_registry import KNOWN_TOOL_NAMES

        names = [t.name for t in create_critical_notes_tools(repo)]
        assert "project_cn_backfill_embeddings" in names
        # The static fallback universe carries the verb too (frozen
        # binary discoverability — same mechanism as the Phase-1 verbs).
        assert "project_cn_backfill_embeddings" in KNOWN_TOOL_NAMES


# =============================================================================
# Test Class: TestCriticalNoteIdResolutionToolLevel — tool-level id resolution
# =============================================================================


class TestCriticalNoteIdResolutionToolLevel:
    """Tool-level id-resolution seams (format variants resolve to stored row)."""

    def _seed(self, repo, project_id):
        return repo.add_critical_note(
            project_id,
            source_agent="leader",
            category="risk",
            priority="high",
            summary="seed note for id resolution",
        )

    def test_remove_format_variant_resolves(self, tools, repo, project_id):
        """Format variants of the stored id resolve; the stored bytes stay.

        (Minor #11: the previous phantom ``for v in variants: pass`` loop
        was deleted — the variant matrix is pinned at the repository seam
        (``tests/unit/repositories/test_critical_note_id_resolution.py``,
        parametrized) and by the per-verb tests below.)
        """
        repo.add_critical_note(
            project_id, source_agent="leader", category="risk",
            priority="high", summary="second seed",
        )
        cid2 = repo.list_critical_notes(project_id)[-1].id
        variant = cid2 + " "
        res = tools["project_cn_remove"].invoke({"project_id": project_id, "entry_id": variant})
        assert res.get("removed") is True, res
        # row gone
        assert repo.get_critical_note(project_id, cid2) is None

    def test_pin_format_variant_resolves(self, tools, repo, project_id):
        note = self._seed(repo, project_id)
        cid = note.id
        variant = cid.upper()
        res = tools["project_cn_pin"].invoke({
            "project_id": project_id, "entry_id": variant, "pinned": True,
        })
        assert "error" not in res, res
        assert res.get("pinned") is True
        # persisted on the right row
        refreshed = repo.get_critical_note(project_id, cid)
        assert refreshed is not None and refreshed.pinned is True

    def test_supersede_format_variant_resolves_and_self_refusal(self, tools, repo, project_id):
        old = self._seed(repo, project_id)
        new = repo.add_critical_note(
            project_id, source_agent="leader", category="risk",
            priority="high", summary="successor note",
        )
        old_v = old.id + " "
        new_v = new.id.upper()
        res = tools["project_cn_supersede"].invoke({
            "project_id": project_id, "old_id": old_v, "new_id": new_v,
        })
        assert "error" not in res, res
        # self-refusal: variants resolving to the same stored id
        same = self._seed(repo, project_id)
        v1 = same.id + " "
        v2 = same.id.upper()
        refused = tools["project_cn_supersede"].invoke({
            "project_id": project_id, "old_id": v1, "new_id": v2,
        })
        assert "error" in refused
        assert "must differ" in refused["error"]

    def test_add_update_path_format_variant(self, tools, repo, project_id):
        note = self._seed(repo, project_id)
        cid = note.id
        variant = "\u200b" + cid
        res = tools["project_cn_add"].invoke({
            "project_id": project_id,
            "category": "risk",
            "priority": "high",
            "summary": "updated via variant",
            "entry_id": variant,
        })
        assert "error" not in res, res
        assert res.get("id") == cid
        assert res.get("summary") == "updated via variant"

    def test_not_found_hint_and_no_auto_apply(self, tools, repo, project_id):
        note = self._seed(repo, project_id)
        cid = note.id
        before = repo.list_critical_notes(project_id)
        before_count = len(before)

        # single-edit neighbour -> hint present
        neighbour = cid[:-1] + ("0" if cid[-1] != "0" else "1")
        res = tools["project_cn_remove"].invoke({
            "project_id": project_id, "entry_id": neighbour,
        })
        assert "error" in res
        assert "Near-match(es):" in res["error"]
        assert repr(cid) in res["error"] or cid in res["error"]
        # no auto-apply: count unchanged
        assert len(repo.list_critical_notes(project_id)) == before_count

        # genuinely far id -> no hint
        far = "00000000-0000-0000-0000-000000000000"
        res2 = tools["project_cn_remove"].invoke({
            "project_id": project_id, "entry_id": far,
        })
        assert "error" in res2
        assert "Near-match(es):" not in res2["error"]
        assert len(repo.list_critical_notes(project_id)) == before_count


# =============================================================================
# Test Class: TestEntryCapCountsActiveRowsOnly — records-capacity Change B
# =============================================================================


class TestEntryCapCountsActiveRowsOnly:
    """The entry cap counts ACTIVE rows only (records-capacity Change B).

    A superseded tombstone occupies NO slot: the pin cap already counts
    active-only (``count_pinned_critical_notes`` — the repository
    precedent), and the entry cap now matches it. A retired note must not
    block new knowledge forever.

    The LIST surface is deliberately UNCHANGED (B3): it still counts TOTAL
    rows and renders superseded rows struck-through (R19).
    """

    @staticmethod
    def _fill(repo, project_id, count, *, priority="medium"):
        """Seed ``count`` ACTIVE rows directly (bulk insert — fast path).

        One transaction for the whole fill: the per-row repository write
        path is exercised by the rows the tests add through the tools; the
        fill only needs a populated ACTIVE store. Returns the row IDS
        (plain strings — the ORM rows are detached after the commit).
        """
        from sqlmodel import Session

        from daemon.repositories.project.models import CriticalNoteModel

        now = datetime.now(timezone.utc).isoformat()
        rows = [
            CriticalNoteModel(
                project_id=project_id,
                source_agent="leader",
                category="pattern",
                priority=priority,
                summary=f"Active fill note {i} unique token {i * 7 + 3}",
                created_at=now,
                updated_at=now,
                last_reviewed_at=now,
            )
            for i in range(count)
        ]
        ids = [row.id for row in rows]
        with Session(repo.engine) as session:
            session.add_all(rows)
            session.commit()
        return ids

    @staticmethod
    def _snapshot(repo, project_id):
        """Field-by-field snapshot of every row (id → row dict)."""
        return {row.id: row.to_dict() for row in repo.list_critical_notes(project_id)}

    @staticmethod
    def _active_ids(repo, project_id):
        return {
            row.id
            for row in repo.list_critical_notes(project_id)
            if row.superseded_by_id is None
        }

    def test_cap_not_hit_when_a_tombstone_occupies_the_last_slot(
        self, tools, repo, project_id
    ):
        """199 ACTIVE + 1 tombstone (200 TOTAL rows) → the add SUCCEEDS.

        Under the old TOTAL-row count this was refused (200 >= 200): the
        tombstone used to hold a cap slot forever.
        """
        rows = self._fill(repo, project_id, _MAX_ENTRIES)
        old_id, new_id = rows[0], rows[1]
        repo.supersede_critical_note(project_id, old_id, new_id)

        # 200 rows exist, but only 199 hold a slot.
        assert len(repo.list_critical_notes(project_id)) == _MAX_ENTRIES
        assert len(self._active_ids(repo, project_id)) == _MAX_ENTRIES - 1

        added = make_note(
            tools,
            project_id=project_id,
            summary="Fresh note lands because the tombstone occupies no slot",
        )
        assert "error" not in added, added

    def test_refusal_at_cap_names_no_rows(self, tools, repo, project_id):
        """At the cap the add is REFUSED, the refusal names NO stored row,
        and the store is untouched (count never decreases)."""
        rows = self._fill(repo, project_id, _MAX_ENTRIES)

        refused = make_note(
            tools,
            project_id=project_id,
            summary="A fresh note that must be refused at the cap",
        )
        assert "error" in refused
        error = refused["error"]
        assert f"cap of {_MAX_ENTRIES}" in error
        assert f"(currently {_MAX_ENTRIES} ACTIVE of {_MAX_ENTRIES} total rows)" in error
        # The cure ladder replaces the eviction-candidate list.
        assert "project_cn_supersede" in error
        assert "NEVER evict or close an OPEN or UNKNOWN defect" in error
        assert "curator pass" in error
        assert "pins have their own cap" in error
        # No row is disclosed.
        assert re.findall(r"id=(\S+)", error) == []
        for row_id in rows:
            assert row_id not in error
        # Refuse-never-evict: the store is unchanged.
        assert len(repo.list_critical_notes(project_id)) == _MAX_ENTRIES
        assert self._active_ids(repo, project_id) == set(rows)

    def test_tombstone_is_never_named_by_the_cap_refusal(
        self, tools, repo, project_id
    ):
        """``_MAX_ENTRIES`` filled + the retired note + its successor ⇒
        ``_MAX_ENTRIES + 1`` ACTIVE rows + 1 tombstone (``_MAX_ENTRIES +
        2`` total rows) → the refusal names NO row at all (the tombstone
        included).

        The tombstone is backdated so that it WOULD lead an oldest-first
        eviction ordering — irrelevant now that the refusal discloses no
        row, but it keeps the test discriminating if a candidate list
        ever returns.
        """
        from sqlmodel import Session

        self._fill(repo, project_id, _MAX_ENTRIES)
        retired = repo.add_critical_note(
            project_id, source_agent="leader", category="pattern",
            priority="medium", summary="The retired note that occupies no slot",
        )
        retired_id = retired.id
        successor = repo.add_critical_note(
            project_id, source_agent="leader", category="pattern",
            priority="medium", summary="The successor of the retired note",
        )
        repo.supersede_critical_note(project_id, retired_id, successor.id)
        # Backdate the tombstone — it predates every other row, so an
        # oldest-first ordering would name it FIRST.
        with Session(repo.engine) as session:
            row = session.get(type(retired), retired_id)
            row.created_at = "2020-01-01T00:00:00+00:00"
            session.commit()
        assert retired_id not in self._active_ids(repo, project_id)

        refused = make_note(
            tools,
            project_id=project_id,
            summary="Another fresh note that must be refused at the cap",
        )
        assert "error" in refused
        # M4: the refusal names the ACTIVE count AND the total row count
        # — the tombstone is counted in the TOTAL, never in the cap.
        active_ids = self._active_ids(repo, project_id)
        total_rows = len(repo.list_critical_notes(project_id))
        assert len(active_ids) == _MAX_ENTRIES + 1
        assert total_rows == _MAX_ENTRIES + 2
        assert "ACTIVE of" in refused["error"]
        assert (
            f"{len(active_ids)} ACTIVE of {total_rows} total rows"
        ) in refused["error"]
        # No row is disclosed by the refusal.
        assert re.findall(r"id=(\S+)", refused["error"]) == []
        assert retired_id not in refused["error"], (
            "a superseded tombstone must never be named by the cap refusal"
        )
        for row_id in self._active_ids(repo, project_id):
            assert row_id not in refused["error"]

    def test_superseded_row_frees_a_cap_slot_and_still_renders_struck_through(
        self, tools, repo, project_id
    ):
        """Full arc: refused at cap → supersede one row → the SAME add lands.

        The tombstone still renders struck-through in the list and the
        list count stays the TOTAL row count (B3 — unchanged semantics).
        """
        rows = self._fill(repo, project_id, _MAX_ENTRIES)
        old_id, new_id = rows[0], rows[1]
        summary = "The note that only lands after a tombstone frees a slot"

        refused = make_note(tools, project_id=project_id, summary=summary)
        assert "error" in refused
        assert f"cap of {_MAX_ENTRIES}" in refused["error"]

        sup = tools["project_cn_supersede"].invoke(
            {"project_id": project_id, "old_id": old_id, "new_id": new_id}
        )
        assert "error" not in sup, sup
        assert sup["superseded_by_id"] == new_id

        added = make_note(tools, project_id=project_id, summary=summary)
        assert "error" not in added, added
        assert added["id"] not in {old_id, new_id}

        listed = tools["project_cn_list"].invoke({"project_id": project_id})
        # B3: the list count is the TOTAL row count — superseded rows are
        # listed (struck-through) by design.
        assert listed["count"] == _MAX_ENTRIES + 1
        tombstone = next(e for e in listed["entries"] if e["id"] == old_id)
        assert tombstone["superseded"] is True
        assert tombstone["display_summary"].startswith("~~")
        assert new_id in tombstone["display_summary"]

    def test_open_defect_row_is_never_auto_evicted(
        self, tools, repo, project_id, monkeypatch
    ):
        """At the cap a refused add removes NOTHING — the live defect row included.

        Removal paths, enumerated by reading the code:

        1. ``repo.remove_critical_note`` — explicit ``project_cn_remove`` only.
        2. ``repo.clear_superseded_by_pointers`` — ``project_cn_remove(cascade=True)`` only.
        3. ``repo.delete(project_id)`` — the project-deletion cascade
           (``sql_delete(CriticalNoteModel)``, repository.py:1570).

        None of them may fire implicitly on a refused add (refuse-never-evict).
        """
        self._fill(repo, project_id, _MAX_ENTRIES - 1)
        defect = repo.add_critical_note(
            project_id, source_agent="leader", category="risk",
            priority="critical",
            summary="LIVE open defect: the ledger cap must never evict this row",
        )
        before = self._snapshot(repo, project_id)
        assert len(before) == _MAX_ENTRIES

        calls: list[str] = []
        repo_type = type(repo)
        for name in ("remove_critical_note", "clear_superseded_by_pointers", "delete"):
            original = getattr(repo_type, name)

            def make_spy(_name, _original):
                def spy(self, *args, **kwargs):
                    calls.append(_name)
                    return _original(self, *args, **kwargs)
                return spy

            monkeypatch.setattr(repo_type, name, make_spy(name, original))

        refused = make_note(
            tools,
            project_id=project_id,
            summary="A note that must be refused at the cap",
        )
        assert "error" in refused
        assert f"cap of {_MAX_ENTRIES}" in refused["error"]

        # No removal path fired on the refused add.
        assert calls == [], f"a removal path fired on a refused add: {calls}"

        # EVERY row survives — field by field.
        after = self._snapshot(repo, project_id)
        assert set(after) == set(before)
        for row_id, fields in before.items():
            assert after[row_id] == fields, f"row {row_id} changed on a refused add"

        # The live defect row keeps every field (never auto-evicted).
        defect_after = repo.get_critical_note(project_id, defect.id)
        assert defect_after is not None
        assert defect_after.priority == "critical"
        assert defect_after.summary == defect.summary
        assert defect_after.superseded_by_id is None
        assert defect_after.to_dict() == before[defect.id]
