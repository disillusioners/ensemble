"""Standalone discrimination legs for the POK write-gate LOSSLESS
INTENTIONAL-SUPERSEDE (fold) path (anomaly 90dd8f71).

TESTER-OWNED module: it deliberately does NOT import the developer's
pack (``tests/unit/tools/test_pok_gate_tool_unit.py``) — every fixture
here is local, so attribution of a failure to THIS module's legs is
unambiguous.

DISCLOSED PRECISION LIMIT (pinned CURRENT, not fixed — leg (c)): the
fold's losslessness check is a PLAIN SUBSTRING test on
whitespace-normalized, casefolded text (``check_fold_lossless`` →
``fold_normalize``, daemon/services/pok_service.py:250-256) with NO
word-boundary logic. A PREFIX-ONLY carry — e.g. carry ``"app"``
against a target body containing ``"appends"`` — therefore PASSES the
containment check even though it attests nothing about the word. The
shipped tool prose discloses exactly this (``daemon/tools/pok.py``
``pok_upsert._full_doc_``: "a carry token can match inside a larger
word (e.g. ``app`` matches ``appends``)" and "a prefix-only carry is
vacuous - substring survival is not meaning survival"). Leg (c) pins
that CURRENT behaviour so a silent tightening (or a silent loosening)
of the check becomes visible.

LEGS
  (a) REWRITTEN-TARGET   — the target row's NON-carry content changes
                           while every declared carry survives → the
                           answer refuses ``pok_fold_target_changed``;
                           nothing is written (one active row, no
                           supersede).
  (b) CARRIES-REFUSAL    — the service refuses at
                           daemon/services/pok_service.py:638-647 for
                           ``carries=[]`` / ``[""]`` / ``"abc"`` → the
                           ACTUAL code ``pok_fold_carries_required``
                           (pinned verbatim); nothing is written.
  (c) SUBSTRING-BOUNDARY — a prefix-only carry PASSES
                           ``check_fold_lossless`` (the disclosed
                           precision limit, pinned CURRENT) while a
                           non-substring carry still refuses
                           ``pok_fold_carry_not_in_target``. Pure
                           function: no store write at all.
  (d) AUTO-MERGE PARITY  — the AUTO-policy immediate-execute fold
                           carries ``expected_target_body`` on its
                           synchronous SECOND upsert
                           (daemon/tools/pok.py:2239) and is NOT
                           refused as lossy (the curator's body is
                           stored, never the judge's rewrite).
  (e) C2 RE-VERIFICATION — fail-closed with a None verdict on the two
                           verdict-carrying sites:
                           (e1) ANSWER-time — a minted gate whose
                                PENDING verdict is None still refuses a
                                diverged target
                                (``pok_fold_target_changed``); nothing
                                is written. The answer path's
                                fail-closed comes from the fold
                                baseline + carries riding the pending,
                                never from the verdict object.
                           (e2) MINT-time — a judge that returns None
                                (no verdict at all) still refuses a
                                LOSSY fold (``pok_fold_fact_loss``);
                                nothing is written and NO pending is
                                minted. The fold guard runs OUTSIDE the
                                gate slot, so a null verdict cannot
                                launder a lossy fold into a write.
  (f) W4 QUESTION        — the fold-path ASK question does NOT carry
                           the self-contradictory clause the branch
                           removed ("a different body means a plain
                           pok_upsert instead" — the b003c9e57 wording
                           at daemon/tools/pok.py:2262-2266, removed by
                           c5809f0a1) and DOES name the
                           ``body_choice="candidate"`` escape (the
                           benign substring keeps the absence
                           assertion non-vacuous).

IMPORT PROOF: the session fixture prints
``[IMPORT-PROOF] daemon=<realpath>`` and every leg asserts that the
imported ``daemon`` package resolves INSIDE the worktree root derived
from THIS file's location (realpath, ``os.sep``-anchored so a sibling
checkout cannot satisfy it) — fail loud with ``AssertionError``.

No LLM, no network, no live store: the judge is a deterministic stub,
the engine is a scratch in-memory SQLite (``sqlite://`` + StaticPool).
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

import daemon  # noqa: F401 — the import-proof subject
import daemon.repositories.pok.models  # noqa: F401 — register the POK tables
from daemon.models.app_settings import AppSetting
from daemon.repositories.pok.models import (
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.repositories.pok.repository import POKRepository
from daemon.services.pok_gate import GateVerdict
from daemon.services.pok_service import POKError, POKService, check_fold_lossless
from daemon.tools import pok as pok_tools
from daemon.tools.pok import create_pok_tools

# ── the import proof ──────────────────────────────────────────────────────

#: THIS file lives at <repo>/tests/unit/tools/test_pok_fold_lossless_tester.py
#: → the worktree root is exactly three parents up.
_REPO_ROOT = os.path.realpath(
    os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..")
)


def _assert_daemon_inside_repo() -> None:
    """Fail LOUD when ``daemon`` resolves outside THIS worktree.

    The shared venv's editable ``.pth`` points at a DEAD worktree, so
    cwd + ``PYTHONPATH`` are the only reasons ``daemon`` resolves inside
    THIS tree — a green run against the wrong tree is worthless.
    """
    resolved = os.path.realpath(daemon.__file__)
    if not resolved.startswith(_REPO_ROOT + os.sep):
        raise AssertionError(
            "[IMPORT-PROOF] FAIL: daemon resolved OUTSIDE this worktree: "
            f"{resolved!r} (expected under {_REPO_ROOT + os.sep!r})"
        )


@pytest.fixture(scope="session", autouse=True)
def _import_proof_session():
    """Session-scoped proof: print the line so it lands in the pack
    output, and assert the resolution is THIS worktree."""
    _assert_daemon_inside_repo()
    print(
        f"[IMPORT-PROOF] daemon={os.path.realpath(daemon.__file__)}",
        flush=True,
    )
    yield


# ── the fixture bodies ────────────────────────────────────────────────────

#: The TARGET row's body (the fold-from row).
TARGET_BODY = "the deploy gate runs first and the ledger appends the row"

#: A clause of the TARGET body the successor must still contain.
CARRY_CLAUSE = "the ledger appends the row"

#: The TARGET body REWRITTEN in its non-carry part (the carry survives).
REWRITTEN_TARGET_BODY = "the deploy gate runs second and the ledger appends the row"

#: The TARGET body GROWN by one fact (every carry survives).
GROWN_TARGET_BODY = TARGET_BODY + " and a new fact lands here"

#: The CANDIDATE body — the TARGET's facts PLUS a new one (a superset).
CANDIDATE_BODY = (
    "the deploy gate runs first and the ledger appends the row and the "
    "promotion waits for the soak"
)

#: The CANDIDATE body with the carried clause DROPPED (the loss).
LOSSY_BODY = "the deploy gate runs first and the promotion waits for the soak"

#: The judge's distinctive proposal text — it must NEVER be stored on a
#: marker gate (its presence in a stored body is the failure signal).
JUDGE_PROPOSAL = "JUDGE REWRITE: drop the ledger clause and invert the outcome"

#: A clause that is NOT in the TARGET body (a vacuous carry).
FOREIGN_CLAUSE = "the auditor reconciles the census"


@pytest.fixture()
def store():
    """A scratch in-memory SQLite engine over the POK tables + the
    settings row (the merge-policy dial writes through the real
    service). No PostgreSQL, no daemon boot."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(
        engine,
        tables=[
            ProjectOperatingKnowledge.__table__,
            ProjectOperatingKnowledgeEmbedding.__table__,
            POKWriteGateLedger.__table__,
            AppSetting.__table__,
        ],
    )
    return engine


def _seed_target(
    engine, slug: str = "fold-01", body: str = TARGET_BODY
) -> ProjectOperatingKnowledge:
    """Seed the ACTIVE fold-from row (the TARGET of the fold)."""
    row = ProjectOperatingKnowledge(
        project_id="p1",
        slug=slug,
        domain="other",
        audience="operation",
        audience_agents=None,
        body=body,
        provenance="observed",
        status="active",
        disputed=False,
        superseded_by_id=None,
        content_sha256="x",
        created_by_agent="developer",
        source_tier="agent",
        pinned=False,
    )
    POKRepository(engine).insert(row)
    return row


def _tools(store, agent_id: str = "developer"):
    """The real POK tool set over the scratch store (a fake manager)."""
    manager = SimpleNamespace(
        _engine=store,
        _instance_repository=SimpleNamespace(
            get=lambda iid: SimpleNamespace(project_id="p1", agent_id=agent_id)
        ),
        _project_repository=SimpleNamespace(
            get=lambda pid: SimpleNamespace(name="proj-one")
        ),
    )
    return create_pok_tools(
        manager, current_instance_id="inst-1", agent_id=agent_id
    )


def _install_judge(monkeypatch, gate_id: str, verdict: str = "MERGE"):
    """A deterministic MERGE verdict with a LOSSY proposal (no LLM).
    ``verdict=None`` mints NO verdict at all (the judge abstains)."""

    def _fake(**kwargs):
        if verdict is None:
            return None
        return GateVerdict(
            verdict=verdict,
            family="redundancy",
            gate_id=gate_id,
            target_slug="fold-01",
            merge_kind="delta",
            proposed_body=JUDGE_PROPOSAL,
            proposed_body_sha256="deadbeef",
        )

    monkeypatch.setattr(pok_tools, "judge_pok_write", _fake)


def _enforce(monkeypatch, on: bool = True):
    """The sibling switches read ON (enforce) — the gate judges."""
    monkeypatch.setattr(pok_tools, "read_gate_switches", lambda engine: (on, False))


def _active_rows(store):
    return POKRepository(store).list_entries("p1", statuses=("active",))


def _all_rows(store):
    return POKRepository(store).list_entries(
        "p1", statuses=("active", "superseded"), include_superseded_of=True
    )


def _ledger(store):
    return POKRepository(store).query_ledger("p1", limit=None)


def _fold_refusal_rows(store):
    """The ledger rows that record a fold refusal (the typed code in
    the explanation)."""
    return [
        r
        for r in _ledger(store)
        if "pok_fold_" in (r.judge_explanation or "")
    ]


def _store_is_untouched(store, target: ProjectOperatingKnowledge) -> None:
    """NOTHING WAS WRITTEN: exactly one row (the seeded target's id) and
    no superseded generation. The row's BODY is asserted separately in
    each leg (the legs legitimately mutate the persisted body BEFORE the
    answer, so the seeded object's in-memory body is stale)."""
    rows = _active_rows(store)
    assert [r.slug for r in rows] == ["fold-01"]
    assert rows[0].id == target.id
    assert len(_all_rows(store)) == 1


# ═══════════════════════════════════════════════════════════════════════════
# the legs
# ═══════════════════════════════════════════════════════════════════════════


class TestFoldLosslessTesterLegs:
    """The tester-owned discrimination legs (a)–(f)."""

    # ── (a) REWRITTEN-TARGET ──────────────────────────────────────────────

    def test_a_rewritten_target_is_refused_with_pok_fold_target_changed(
        self, store, monkeypatch
    ) -> None:
        """(a) — the target row's NON-carry content changes between mint
        and answer while every declared carry survives → the answer
        refuses ``pok_fold_target_changed`` and NOTHING is written."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, "g-tester-a")
        tools = _tools(store)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        assert out["action"] == "confirmation_required"
        # REWRITE the target's non-carry part (the carry survives).
        with Session(store) as session:
            row = session.get(ProjectOperatingKnowledge, target.id)
            row.body = REWRITTEN_TARGET_BODY
            session.add(row)
            session.commit()
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["code"] == "pok_fold_target_changed"
        assert "changed between" in answer["error"]
        # NOTHING was written: the rewritten row is untouched, no
        # supersede generation exists.
        _store_is_untouched(store, target)
        rows = _active_rows(store)
        assert rows[0].body == REWRITTEN_TARGET_BODY
        # The refusal is LEDGERED fail-closed (census-visible: verdict
        # REJECT, never None — pok_librarian tallies `elif row.verdict:`).
        refusals = [
            r
            for r in _fold_refusal_rows(store)
            if "pok_fold_target_changed" in (r.judge_explanation or "")
        ]
        assert len(refusals) == 1
        assert refusals[0].verdict == "REJECT"
        assert refusals[0].phase == "ASK_ANSWERED"
        assert refusals[0].executed is False

    # ── (b) CARRIES-REFUSAL pins ─────────────────────────────────────────

    @pytest.mark.parametrize(
        "carries",
        [
            pytest.param([], id="empty-list"),
            pytest.param([""], id="blank-string-clause"),
            pytest.param("abc", id="non-list-string"),
        ],
    )
    def test_b_carries_refusals_are_pinned(
        self, store, carries
    ) -> None:
        """(b) — the service refuses at
        daemon/services/pok_service.py:638-647 for carries=[] / [""] /
        "abc" with the ACTUAL code ``pok_fold_carries_required``; the
        seeded row is untouched."""
        _assert_daemon_inside_repo()
        target = _seed_target(store)
        svc = POKService(store)
        with pytest.raises(POKError) as excinfo:
            svc.upsert(
                project_id="p1",
                slug="fold-01",
                body=CANDIDATE_BODY,
                agent_id="developer",
                intentional_supersede=True,
                carries=carries,
            )
        assert excinfo.value.code == "pok_fold_carries_required"
        assert "non-empty 'carries'" in excinfo.value.message
        # NOTHING was written: the guard runs BEFORE any prior
        # resolution, supersede or insert.
        _store_is_untouched(store, target)

    # ── (c) SUBSTRING-BOUNDARY behaviour pin ─────────────────────────────

    def test_c_prefix_only_carry_passes_the_substring_containment(
        self, store
    ) -> None:
        """(c) — a PREFIX-ONLY carry ("app" vs a target body containing
        "appends") PASSES ``check_fold_lossless``: the matching is a
        plain substring test with NO word-boundary check (the disclosed
        precision limit, daemon/services/pok_service.py:250-256). The
        control pins the same check's refusal for a carry that is not a
        substring at all — proving the pass is the substring semantics,
        not a missing check. Pure function: no store write."""
        _assert_daemon_inside_repo()
        target = _seed_target(store, body="the deploy gate appends rows")
        # The prefix-only carry PASSES containment (CURRENT behaviour).
        assert (
            check_fold_lossless(
                "the deploy gate appends rows",
                "the deploy gate appends rows and more",
                ["app"],
            )
            is None
        )
        # CONTROL: a carry that is not a substring of the target still
        # refuses with the exact typed code.
        with pytest.raises(POKError) as excinfo:
            check_fold_lossless(
                "the deploy gate appends rows",
                "the deploy gate appends rows and more",
                ["apps"],
            )
        assert excinfo.value.code == "pok_fold_carry_not_in_target"
        assert "'apps'" in excinfo.value.message
        # NOTHING was written: the leg never called the write path.
        _store_is_untouched(store, target)

    # ── (d) AUTO-MERGE PARITY ────────────────────────────────────────────

    def test_d_auto_policy_fold_passes_the_target_baseline_on_the_second_upsert(
        self, store, monkeypatch
    ) -> None:
        """(d) — the AUTO-policy immediate-execute fold runs a SECOND
        synchronous upsert and it carries the mint-time target baseline
        (daemon/tools/pok.py:2239). The fold is NOT refused as lossy and
        the curator's body is stored (never the judge's rewrite)."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, "g-tester-d")
        from daemon.services.settings_service import SettingsService

        SettingsService(engine=store).set_override(
            "pok_gate.merge_policy", "AUTO"
        )
        seen: list[dict] = []
        original = POKService.upsert

        def _spy(self, **kwargs):
            seen.append(kwargs)
            return original(self, **kwargs)

        monkeypatch.setattr(POKService, "upsert", _spy)
        tools = _tools(store)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        # The fold EXECUTED (never refused as lossy).
        assert out["action"] == "merged"
        assert "code" not in out
        assert out.get("merge_kind") == "delta"
        # The SECOND (immediate-execute) call carries the mint-time
        # baseline; the FIRST (mint-time) call legitimately has none.
        assert len(seen) >= 2
        assert seen[0].get("expected_target_body") is None
        assert seen[-1].get("expected_target_body") == TARGET_BODY
        assert seen[-1].get("intentional_supersede") is True
        assert seen[-1].get("carries") == [CARRY_CLAUSE]
        # The curator's body is stored — never the judge's rewrite.
        rows = _active_rows(store)
        assert len(rows) == 1
        assert rows[0].slug == "fold-01"
        assert rows[0].body == CANDIDATE_BODY
        assert JUDGE_PROPOSAL not in rows[0].body
        assert rows[0].id != target.id  # a supersede, not a rewrite

    # ── (e) C2 re-verification: fail-closed on a None verdict ────────────

    def test_e1_a_none_pending_verdict_still_fails_closed_at_answer_time(
        self, store, monkeypatch
    ) -> None:
        """(e1) ANSWER-time — a minted gate whose PENDING verdict is
        None must be refused / not persisted: the answer path re-runs
        the fold guard from the pending's BASELINE + carries (never from
        the verdict object), so a diverged target refuses
        ``pok_fold_target_changed`` and nothing is written."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, "g-tester-e1")
        tools = _tools(store)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        assert out["action"] == "confirmation_required"
        pending = pok_tools._PENDING_GATES.get(out["gate_id"])
        assert pending is not None
        assert pending.intentional_supersede is True
        assert pending.fold_target_body == TARGET_BODY
        # Simulate a pending that LOST its verdict.
        pending.verdict = None
        # GROW the target (every carry survives — only the baseline
        # diverges) and answer.
        with Session(store) as session:
            row = session.get(ProjectOperatingKnowledge, target.id)
            row.body = GROWN_TARGET_BODY
            session.add(row)
            session.commit()
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["code"] == "pok_fold_target_changed"
        # NOTHING was written: the grown row is untouched, no supersede.
        _store_is_untouched(store, target)
        rows = _active_rows(store)
        assert rows[0].body == GROWN_TARGET_BODY
        refusals = [
            r
            for r in _fold_refusal_rows(store)
            if "pok_fold_target_changed" in (r.judge_explanation or "")
        ]
        assert len(refusals) == 1
        assert refusals[0].verdict == "REJECT"
        assert refusals[0].executed is False

    def test_e2_a_none_judge_verdict_still_fails_closed_at_mint_time(
        self, store, monkeypatch
    ) -> None:
        """(e2) MINT-time — minting with a None verdict (the judge
        abstains entirely) must fail closed on a LOSSY fold: the fold
        guard runs OUTSIDE the gate slot, so the lossy candidate refuses
        ``pok_fold_fact_loss``, nothing is written and NO pending is
        minted (a null verdict cannot become an answerable ASK)."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, "g-tester-e2", verdict=None)
        pending_before = len(pok_tools._PENDING_GATES)
        tools = _tools(store)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": LOSSY_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        assert out["code"] == "pok_fold_fact_loss"
        assert CARRY_CLAUSE in out["error"]
        # NOTHING was written: the lossy fold never landed.
        _store_is_untouched(store, target)
        # NO pending was minted from a null verdict.
        assert len(pok_tools._PENDING_GATES) == pending_before
        # The refusal is LEDGERED at the tool layer (ADMISSION,
        # verdict REJECT — never None — executed=False).
        refusals = [
            r
            for r in _fold_refusal_rows(store)
            if "pok_fold_fact_loss" in (r.judge_explanation or "")
        ]
        assert len(refusals) == 1
        assert refusals[0].verdict == "REJECT"
        assert refusals[0].phase == "ADMISSION"
        assert refusals[0].executed is False

    # ── (f) W4 QUESTION pin ──────────────────────────────────────────────

    def test_f_the_fold_ask_question_does_not_carry_the_old_contradiction(
        self, store, monkeypatch
    ) -> None:
        """(f) — the fold-path ASK question must NOT carry the old
        self-contradictory clause ("a different body means a plain
        pok_upsert instead" — it claimed the escape was a re-mint while
        naming the escape) and MUST name the ``body_choice="candidate"``
        escape (the benign substrings keep the absence non-vacuous)."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        _seed_target(store)
        _install_judge(monkeypatch, "g-tester-f")
        tools = _tools(store)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        assert out["action"] == "confirmation_required"
        question = out["question"]
        # The OLD contradictory clause is ABSENT (removed by c5809f0a1).
        assert "a different body means a plain pok_upsert" not in question
        assert "so a different body means a plain pok_upsert instead" not in question
        # ROUND-3 (cycle-3 craft): the CORRECTED sentence is PRESENT, so
        # the pin covers BOTH directions (the absence above would also
        # pass if the whole sentence were missing).
        assert "Any other body means a plain pok_upsert." in question
        # The escape IS named — the assertion cannot pass vacuously.
        assert 'body_choice="candidate"' in question
        assert "writes your own body instead of the judge's proposal" in question
        assert "confirm the merge" in question
        # NOTHING was written: the mint leaves the fold unexecuted.
        rows = _active_rows(store)
        assert [r.slug for r in rows] == ["fold-01"]
        assert rows[0].body == TARGET_BODY
        assert len(_all_rows(store)) == 1
