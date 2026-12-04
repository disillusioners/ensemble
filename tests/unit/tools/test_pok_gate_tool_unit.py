"""POK write-gate TOOL pack (Wave 2 Phase 8) — the authority split, the
ASK round-trip, the G1 answer tool, and the fork pins.

Legs: the gate NEVER writes and the TOOL executes; the audit records
BOTH the verdict and the execution (two rows for a plain chain, three
for the ASK chain); the "confirmation required" payload; the G1 answer
path (confirm / decline / the six typed refusals — a missing or
unclassifiable answer NEVER defaults to accept); the MERGE legs (the
no-delta merge writes NO row and stamps the target's verify_count; the
delta merge asks under the default policy and executes on
confirmation); the tier pre-check (a pinned target is routed to the
curator, never auto-merged); the R-RET rename (the write lands on the
proposed slug); the curate-path archive basis (LEDGERED); the
credential-shape scan (the raw value never reaches the ledger); the
two sibling switches (both OFF at build); the ``pok_gate_answer``
registration (KNOWN_TOOL_NAMES 269 → 270); the gate slot (a no-op
short-circuits BEFORE the gate; a supersede IS judged).

The judge is REPLACED by a deterministic stub in every exercise — no
LLM, no network, no live store (a scratch in-memory SQLite engine).
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

import daemon.constants as constants
import daemon.repositories.pok.models  # noqa: F401
from daemon.models.app_settings import AppSetting
from daemon.repositories.pok.models import (
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.repositories.pok.repository import POKRepository
from daemon.services.pok_gate import GateVerdict
from daemon.tools import pok as pok_tools
from daemon.tools.pok import create_pok_tools


@pytest.fixture()
def tool_env(monkeypatch):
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
            # The merge-policy dial tests (W-1) read/write the
            # DB-backed settings row through the real service.
            AppSetting.__table__,
        ],
    )

    class FakeProjectRepo:
        def get(self, pid):
            if pid == "default-x":
                return SimpleNamespace(name="__system_default__")
            return SimpleNamespace(name="proj-one")

    def make_repo(project_id, agent_id):
        class FakeRepo:
            def get(self, iid):
                return SimpleNamespace(project_id=project_id, agent_id=agent_id)

        return FakeRepo()

    saved = constants.SYSTEM_DEFAULT_PROJECT_ID
    state = SimpleNamespace(
        engine=engine,
        make_repo=make_repo,
        project_repo=FakeProjectRepo(),
        saved_default=saved,
    )
    yield state
    constants.SYSTEM_DEFAULT_PROJECT_ID = saved


def _manager(tool_env, project_id, agent_id):
    return SimpleNamespace(
        _engine=tool_env.engine,
        _instance_repository=tool_env.make_repo(project_id, agent_id),
        _project_repository=tool_env.project_repo,
    )


def _tools(tool_env, project_id="p1", agent_id="developer"):
    return create_pok_tools(
        _manager(tool_env, project_id, agent_id),
        current_instance_id="inst-1",
        agent_id=agent_id,
    )


def _install_judge(monkeypatch, verdict: GateVerdict, calls: list | None = None):
    """Replace the judge with a deterministic verdict (no LLM)."""

    def _fake(**kwargs):
        if calls is not None:
            calls.append(kwargs)
        return verdict

    monkeypatch.setattr(pok_tools, "judge_pok_write", _fake)


def _enforce(monkeypatch, on: bool = True):
    monkeypatch.setattr(
        pok_tools, "read_gate_switches", lambda engine: (on, False)
    )


def _ledger(tool_env, project_id="p1"):
    return POKRepository(tool_env.engine).query_ledger(project_id, limit=None)


# ── the PART C fallback harness ────────────────────────────────────────────
#
# The four D2 unavailability reasons — the discriminator set of
# ``POKGateUnavailable``. They keep their tokens and their meaning; the
# fallback NEVER renames them and NEVER adds one of its own.

UNAVAILABLE_REASONS = ("timeout", "truncated", "unparsable", "llm_error")

#: The marker prefix the fallback stamps on the ledger rows (and the
#: admission token on the success envelope).
FALLBACK_MARKER = "[heuristic-fallback]"


def _install_unavailable_judge(monkeypatch, reason: str):
    """The judge seam is UNAVAILABLE (no LLM, no network)."""

    def _boom(**kwargs):
        from daemon.services.pok_gate import POKGateUnavailable

        raise POKGateUnavailable(reason)

    monkeypatch.setattr(pok_tools, "judge_pok_write", _boom)


def _tools_with_cap(tool_env, cap: int, project_id="p1", agent_id="developer"):
    """The tools with a SMALL active cap (the refusal is reachable
    without seeding thousands of rows)."""
    manager = _manager(tool_env, project_id, agent_id)
    manager.config = SimpleNamespace(
        limits=SimpleNamespace(pok_active_cap_per_project=cap)
    )
    return create_pok_tools(
        manager,
        current_instance_id="inst-1",
        agent_id=agent_id,
    )


@pytest.fixture()
def fallback_counter(monkeypatch):
    """A FRESH process-local fallback counter (the real one is
    process-global by design — the durable record is the ledger)."""
    monkeypatch.setattr(pok_tools, "HEURISTIC_FALLBACK_COUNTER", {})
    return pok_tools.HEURISTIC_FALLBACK_COUNTER


def _marker_rows(tool_env, project_id="p1"):
    """The ledger rows that carry the heuristic-fallback marker."""
    return [
        r
        for r in _ledger(tool_env, project_id)
        if (r.judge_explanation or "").startswith(FALLBACK_MARKER)
    ]


# ── the authority split (T8.1 / T8.2 / T8.3) ──────────────────────────────


class TestAuthoritySplit:
    def test_the_gate_writes_nothing_and_the_tool_executes(self, tool_env, monkeypatch) -> None:
        """T8.1 — the gate is a pure verdict function; the TOOL writes."""
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch, GateVerdict(verdict="ACCEPT", family="scope", gate_id="g-1")
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "fact-01", "body": "the deploy gate runs first", "reason": "the invariant"}
        )
        assert out["action"] == "created"
        # ONE knowledge row exists — the tool wrote it, not the gate.
        # The STANDING-DEFECT RESIDUAL rows ride along: they are the
        # gate path's own writer (the Q-2 ruling — no boot-time seed),
        # and they are dispositions, not gate events.
        rows = POKRepository(tool_env.engine).query_ledger("p1", limit=None)
        gate_rows = [r for r in rows if not (r.gate_id or "").startswith("standing-defect:")]
        assert len(gate_rows) == 2  # the ADMISSION verdict + the EXECUTION
        assert {r.phase for r in gate_rows} == {"ADMISSION", "EXECUTION"}
        assert all(r.gate_id == "g-1" for r in gate_rows)
        residual = [
            r for r in rows if (r.gate_id or "").startswith("standing-defect:")
        ]
        assert len(residual) == 2  # the two standing defects

    def test_the_execution_row_rides_the_write_transaction(self, tool_env, monkeypatch) -> None:
        """§13.10 — the EXECUTION row is written with the write."""
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch, GateVerdict(verdict="ACCEPT", family="scope", gate_id="g-2")
        )
        tools = _tools(tool_env)
        tools[0].invoke(
            {"slug": "fact-02", "body": "the deploy gate runs first", "reason": "the invariant"}
        )
        rows = _ledger(tool_env)
        execution = [r for r in rows if r.phase == "EXECUTION"]
        assert len(execution) == 1
        assert execution[0].executed is True
        assert execution[0].entry_id

    def test_a_no_op_short_circuits_before_the_gate(self, tool_env, monkeypatch) -> None:
        """D5 — the exact-dup no-op NEVER reaches the gate."""
        _enforce(monkeypatch)
        calls: list = []
        _install_judge(
            monkeypatch, GateVerdict(verdict="ACCEPT", family="scope", gate_id="g-3"), calls
        )
        tools = _tools(tool_env)
        first = tools[0].invoke(
            {"slug": "fact-03", "body": "the same body", "reason": "the invariant"}
        )
        assert first["action"] == "created"
        second = tools[0].invoke(
            {"slug": "fact-03", "body": "the same body", "reason": "the invariant"}
        )
        assert second["action"] == "no-op"
        assert len(calls) == 1  # the no-op did NOT call the gate

    def test_a_supersede_is_judged(self, tool_env, monkeypatch) -> None:
        """T8.9 — a supersede IS judged (the digest carries the prior)."""
        _enforce(monkeypatch)
        calls: list = []
        _install_judge(
            monkeypatch, GateVerdict(verdict="ACCEPT", family="scope", gate_id="g-4"), calls
        )
        tools = _tools(tool_env)
        tools[0].invoke({"slug": "fact-04", "body": "v1", "reason": "the invariant"})
        tools[0].invoke({"slug": "fact-04", "body": "v2 differs", "reason": "the invariant"})
        assert len(calls) == 2


# ── the ASK round-trip (T8.4 / T8.7) ───────────────────────────────────────


class TestAskRoundTrip:
    def test_an_ask_returns_a_confirmation_required_payload_and_writes_nothing(
        self, tool_env, monkeypatch
    ) -> None:
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="reason",
                gate_id="g-ask",
                question="which invariant does this protect?",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "fact-ask", "body": "the body", "reason": "the invariant"}
        )
        assert out["action"] == "confirmation_required"
        assert out["gate_id"] == "g-ask"
        assert out["question"]
        # NOTHING was written.
        rows = POKRepository(tool_env.engine).query_ledger("p1", limit=None)
        entry_rows = [r for r in rows if r.phase == "EXECUTION"]
        assert entry_rows == []
        # The ASK_MINTED row IS there (the standing-defect residual rows
        # ride along on the gate path — dispositions, not gate events).
        gate_rows = [
            r for r in rows if not (r.gate_id or "").startswith("standing-defect:")
        ]
        assert [r.phase for r in gate_rows] == ["ASK_MINTED"]

    def test_a_confirming_answer_executes_the_write(self, tool_env, monkeypatch) -> None:
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="reason",
                gate_id="g-ask2",
                question="which invariant?",
            ),
        )
        tools = _tools(tool_env)
        tools[0].invoke({"slug": "fact-ask2", "body": "the body", "reason": "the invariant"})
        answer = tools[3].invoke({"gate_id": "g-ask2", "answer": "yes, confirmed"})
        assert answer["written"] is True
        assert answer["slug"] == "fact-ask2"
        rows = _ledger(tool_env)
        phases = [r.phase for r in rows]
        assert "ASK_MINTED" in phases
        assert "ASK_ANSWERED" in phases
        assert "ASK_EXECUTED" in phases

    def test_a_declining_answer_writes_nothing(self, tool_env, monkeypatch) -> None:
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="reason",
                gate_id="g-ask3",
                question="which invariant?",
            ),
        )
        tools = _tools(tool_env)
        tools[0].invoke({"slug": "fact-ask3", "body": "the body", "reason": "the invariant"})
        answer = tools[3].invoke({"gate_id": "g-ask3", "answer": "no, declined"})
        assert answer["written"] is False
        rows = _ledger(tool_env)
        assert "ASK_EXECUTED" not in [r.phase for r in rows]

    def test_an_unclassifiable_answer_never_defaults_to_accept(
        self, tool_env, monkeypatch
    ) -> None:
        """T8.7 / the Emperor's catch — a garbage answer writes nothing."""
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="reason",
                gate_id="g-ask4",
                question="which invariant?",
            ),
        )
        tools = _tools(tool_env)
        tools[0].invoke({"slug": "fact-ask4", "body": "the body", "reason": "the invariant"})
        answer = tools[3].invoke({"gate_id": "g-ask4", "answer": "hmm, maybe later"})
        assert answer["code"] == "pok_gate_answer_unrecognized"
        rows = _ledger(tool_env)
        assert "ASK_EXECUTED" not in [r.phase for r in rows]

    def test_a_missing_answer_is_refused(self, tool_env, monkeypatch) -> None:
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="reason",
                gate_id="g-ask5",
                question="which invariant?",
            ),
        )
        tools = _tools(tool_env)
        tools[0].invoke({"slug": "fact-ask5", "body": "the body", "reason": "the invariant"})
        answer = tools[3].invoke({"gate_id": "g-ask5", "answer": "   "})
        assert answer["code"] == "pok_gate_answer_required"

    def test_an_unknown_gate_is_refused(self, tool_env) -> None:
        tools = _tools(tool_env)
        answer = tools[3].invoke({"gate_id": "nope", "answer": "yes"})
        assert answer["code"] == "pok_gate_unknown"

    def test_a_foreign_agent_cannot_answer(self, tool_env, monkeypatch) -> None:
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="reason",
                gate_id="g-ask6",
                question="which invariant?",
            ),
        )
        tools = _tools(tool_env)
        tools[0].invoke({"slug": "fact-ask6", "body": "the body", "reason": "the invariant"})
        other = create_pok_tools(
            _manager(tool_env, "p1", "leader"),
            current_instance_id="inst-2",
            agent_id="leader",
        )
        answer = other[3].invoke({"gate_id": "g-ask6", "answer": "yes"})
        assert answer["code"] == "pok_gate_not_owner"

    def test_a_second_answer_is_an_audited_no_op(self, tool_env, monkeypatch) -> None:
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="reason",
                gate_id="g-ask7",
                question="which invariant?",
            ),
        )
        tools = _tools(tool_env)
        tools[0].invoke({"slug": "fact-ask7", "body": "the body", "reason": "the invariant"})
        tools[3].invoke({"gate_id": "g-ask7", "answer": "yes"})
        again = tools[3].invoke({"gate_id": "g-ask7", "answer": "yes"})
        assert again["code"] == "pok_gate_already_answered"


# ── the MERGE legs (T7.6 / T8.2 / T8.12 / phase11 T12) ────────────────────


class TestMergeLegs:
    def _seed_target(self, tool_env, slug="target-01", pinned=False, tier="agent"):
        repo = POKRepository(tool_env.engine)
        row = ProjectOperatingKnowledge(
            project_id="p1",
            slug=slug,
            domain="other",
            audience="operation",
            audience_agents=None,
            body="the target row body",
            provenance="observed",
            status="active",
            disputed=False,
            superseded_by_id=None,
            content_sha256="x",
            created_by_agent="developer",
            source_tier=tier,
            pinned=pinned,
        )
        repo.insert(row)
        return row

    def test_a_no_delta_merge_writes_no_row_and_stamps_the_target(
        self, tool_env, monkeypatch
    ) -> None:
        """T7.6 / F2 — a no-delta merge is NEVER a write."""
        _enforce(monkeypatch)
        target = self._seed_target(tool_env)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-merge",
                target_slug="target-01",
                merge_kind="no_delta",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "new-one", "body": "the same fact", "reason": "the invariant"}
        )
        assert out["action"] == "merged"
        assert out["executed"] is False
        # No second row was written.
        rows = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert [r.slug for r in rows] == ["target-01"]
        # The target's verify_count was stamped (the first real writer).
        stamped = POKRepository(tool_env.engine).get(target.id)
        assert (stamped.verify_count or 0) >= 1

    def test_a_delta_merge_asks_by_default_and_executes_on_confirmation(
        self, tool_env, monkeypatch
    ) -> None:
        """F2 — the default policy is ASK_WITH_PROPOSAL."""
        _enforce(monkeypatch)
        target = self._seed_target(tool_env)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-merge2",
                target_slug="target-01",
                merge_kind="delta",
                proposed_body="the target row body plus the nuance",
                proposed_body_sha256="deadbeef",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "new-two", "body": "the same fact", "reason": "the invariant"}
        )
        assert out["action"] == "confirmation_required"
        assert out["target_slug"] == "target-01"
        # The FULL target body rides the payload (not the 80-char slice).
        assert out["target_body"] == "the target row body"
        answer = tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes, confirmed"})
        assert answer["written"] is True
        # The merge is COUNT-PRESERVING: one active row, the target's
        # slug, the new body.
        rows = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert len(rows) == 1
        assert rows[0].slug == "target-01"
        assert rows[0].body == "the target row body plus the nuance"

    def test_a_pinned_target_is_routed_to_the_curator(self, tool_env, monkeypatch) -> None:
        """T8.12 — an untouchable target is NEVER auto-merged."""
        _enforce(monkeypatch)
        self._seed_target(tool_env, pinned=True)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-merge3",
                target_slug="target-01",
                merge_kind="delta",
                proposed_body="the merged body",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "new-three", "body": "the same fact", "reason": "the invariant"}
        )
        assert out["action"] == "confirmation_required"
        assert out["routed_to"] == "curator"
        assert "curator" in out["question"]


# ── the R-RET rename (T8.15) ───────────────────────────────────────────────


class TestRetrievabilityRename:
    def test_the_rename_lands_on_the_proposed_slug(self, tool_env, monkeypatch) -> None:
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="boundary",
                gate_id="g-ret",
                question="re-slug it",
                proposed_slug="deploy-01-smoke-gate",
                retrievability_flagged=True,
                rule_applied="R-RET",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "zzz-99-placeholder",
                "body": "the deploy pipeline must run the smoke gate",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "confirmation_required"
        assert out["proposed_slug"] == "deploy-01-smoke-gate"
        answer = tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes"})
        assert answer["written"] is True
        assert answer["slug"] == "deploy-01-smoke-gate"
        rows = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert [r.slug for r in rows] == ["deploy-01-smoke-gate"]


class TestRetrievabilityRenameCountNeutrality:
    """Wave-2 code review C-1 (fixed in the Phase-12 addendum round).

    The previously UNTESTED combination: an ACTIVE prior under the
    mis-slugged slug + an R-RET rename + a confirming answer. The
    confirming write must take the COUNT-PRESERVING supersede leg —
    the prior row is superseded under the renamed slug (T8.15 count-
    neutrality), never left active while a second row is inserted.
    """

    def _seed_prior(self, tool_env, slug="zzz-99-placeholder"):
        repo = POKRepository(tool_env.engine)
        row = ProjectOperatingKnowledge(
            project_id="p1",
            slug=slug,
            domain="other",
            audience="operation",
            audience_agents=None,
            body="the OLD body under the mis-slugged row",
            provenance="observed",
            status="active",
            disputed=False,
            superseded_by_id=None,
            content_sha256="sha-c1-prior",
            created_by_agent="developer",
            verify_count=3,  # a lineage the successor must inherit
            last_verified="2026-11-01T00:00:00+00:00",
        )
        repo.insert(row)
        return row

    def test_a_confirmed_rename_supersedes_the_prior_count_neutral(
        self, tool_env, monkeypatch
    ) -> None:
        """C-1: prior + rename + confirm ⇒ SUPERSEDE, not new-write."""
        _enforce(monkeypatch)
        prior = self._seed_prior(tool_env)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="boundary",
                gate_id="g-c1",
                question="re-slug it",
                proposed_slug="deploy-01-smoke-gate",
                retrievability_flagged=True,
                rule_applied="R-RET",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "zzz-99-placeholder",
                "body": "the deploy pipeline must run the smoke gate",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "confirmation_required"
        assert out["proposed_slug"] == "deploy-01-smoke-gate"
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["written"] is True
        # The write is a SUPERSEDE of the prior, under the renamed slug.
        assert answer["action"] == "superseded"
        assert answer["superseded_id"] == prior.id
        assert answer["slug"] == "deploy-01-smoke-gate"
        repo = POKRepository(tool_env.engine)
        # COUNT-NEUTRAL (T8.15): exactly ONE active row — one before,
        # one after. The new-write leg would have left TWO.
        active = repo.list_entries("p1", statuses=("active",))
        assert len(active) == 1
        assert active[0].slug == "deploy-01-smoke-gate"
        # The OLD slug is superseded — not active, not lost.
        old = repo.get(prior.id)
        assert old.status == "superseded"
        assert old.superseded_by_id == active[0].id
        # The verify_count lineage CARRIED (the T11.16 counter-pin
        # family: the counter carry-over at supersede_and_insert).
        assert (active[0].verify_count or 0) == 3
        assert active[0].last_verified == "2026-11-01T00:00:00+00:00"

    def test_the_rename_execution_is_ledgered_with_the_superseded_prior(
        self, tool_env, monkeypatch
    ) -> None:
        """The ASK_EXECUTED audit row records WHICH prior was
        superseded (the pre-rename slug) — the durable record of the
        count-neutral rename."""
        _enforce(monkeypatch)
        prior = self._seed_prior(tool_env)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="boundary",
                gate_id="g-c1-ledger",
                question="re-slug it",
                proposed_slug="deploy-01-smoke-gate",
                retrievability_flagged=True,
                rule_applied="R-RET",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "zzz-99-placeholder",
                "body": "the deploy pipeline must run the smoke gate",
                "reason": "the invariant",
            }
        )
        tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes, confirmed"})
        rows = _ledger(tool_env, project_id="p1")
        executed = [r for r in rows if r.phase == "ASK_EXECUTED"]
        assert len(executed) == 1
        assert executed[0].target_slug == "zzz-99-placeholder"


# ── the shadow posture (T8.8) ──────────────────────────────────────────────


class TestShadowPosture:
    def test_in_shadow_the_judge_never_refuses_a_write(self, tool_env, monkeypatch) -> None:
        _enforce(monkeypatch, on=False)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="REJECT", family="boundary", gate_id="g-shadow", advisory=True
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "fact-shadow", "body": "the body", "reason": "the invariant"}
        )
        assert out["action"] == "created"

    def test_in_shadow_an_ask_is_advisory_only(self, tool_env, monkeypatch) -> None:
        """T8.8 — the shadow ASK mints NO pending state and returns NO
        "confirmation required" payload."""
        _enforce(monkeypatch, on=False)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="reason",
                gate_id="g-shadow2",
                question="which invariant?",
                advisory=True,
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "fact-shadow2", "body": "the body", "reason": "the invariant"}
        )
        assert out["action"] == "created"
        rows = _ledger(tool_env)
        phases = [r.phase for r in rows]
        assert "ASK_SHADOW" in phases
        assert "ASK_MINTED" not in phases


# ── the mode-match replay (F2) ─────────────────────────────────────────────


class TestModeMatchReplay:
    """F2 — a cached verdict replays ONLY in the mode it was judged in.

    A shadow-era entry replayed after the enforcement switch flips ON
    would fail OPEN (an advisory verdict refuses nothing); an
    enforcement-era entry replayed under shadow would gate a write the
    operator switched to advisory. Either mismatch ⇒ RE-JUDGE.
    """

    def _install_llm(self, monkeypatch) -> list:
        """Replace the house LLM seam with a counting fake."""
        from daemon.services import pok_gate as gate_mod

        calls: list = []

        def _fake(llm_config, prompt, **kwargs):
            calls.append(prompt)
            return json.dumps(
                {
                    "verdict": "ACCEPT",
                    "family": "scope",
                    "explanation": "ok",
                    "alternative": None,
                    "confidence": 0.9,
                }
            )

        monkeypatch.setattr(gate_mod, "_house_llm_call", _fake)
        return calls

    def test_the_next_upsert_re_judges_after_the_switch_flips(
        self, tool_env, monkeypatch
    ) -> None:
        """The dispatch's acceptance: cache under shadow, flip the
        switch ON in-process, and prove the next upsert RE-JUDGES."""
        calls = self._install_llm(monkeypatch)
        pok_tools._GATE_CACHE.clear()
        _enforce(monkeypatch, on=False)  # SHADOW
        tools = _tools(tool_env)
        first = tools[0].invoke(
            {
                "slug": "deploy-01-gate",
                "body": "the deploy gate runs first",
                "reason": "the invariant",
            }
        )
        assert first["action"] == "created"
        assert len(calls) == 1

        # The active row is retired so the SAME (slug, body, reason)
        # write is no longer a no-op — it reaches the gate again, with
        # the SAME cache key (project + slug + body hash + reason hash).
        curator = _tools(tool_env, agent_id="leader")
        archived = curator[2].invoke(
            {"slug": "deploy-01-gate", "archived": True, "basis": "NOW-FALSE"}
        )
        assert archived["action"] == "curated"

        # The enforcement switch flips ON (in-process).
        _enforce(monkeypatch, on=True)
        second = tools[0].invoke(
            {
                "slug": "deploy-01-gate",
                "body": "the deploy gate runs first",
                "reason": "the invariant",
            }
        )
        assert second["action"] == "created"
        assert len(calls) == 2, (
            "the shadow-era verdict replayed after the enforcement flip — "
            "the gate fails OPEN (D2 is fail-closed)"
        )

    def test_a_same_mode_upsert_still_replays(self, tool_env, monkeypatch) -> None:
        """The mode-match must not break the replay it protects."""
        calls = self._install_llm(monkeypatch)
        pok_tools._GATE_CACHE.clear()
        _enforce(monkeypatch, on=False)  # SHADOW
        tools = _tools(tool_env)
        tools[0].invoke(
            {
                "slug": "deploy-02-gate",
                "body": "the deploy gate runs first",
                "reason": "the invariant",
            }
        )
        curator = _tools(tool_env, agent_id="leader")
        curator[2].invoke(
            {"slug": "deploy-02-gate", "archived": True, "basis": "NOW-FALSE"}
        )
        tools[0].invoke(
            {
                "slug": "deploy-02-gate",
                "body": "the deploy gate runs first",
                "reason": "the invariant",
            }
        )
        assert len(calls) == 1, "the same-mode entry did not replay"


# ── the unavailable-judge contract (PART C) ─────────────────────────────────


class TestUnavailableJudge:
    """PART C — the D2 fail-closed pin, SUPERSEDED by the Emperor's ruling.

    The legacy node ids were
    ``TestFailClosed::test_an_unavailable_judge_writes_nothing_in_enforce_mode``
    and ``TestFailClosed::test_in_shadow_an_unavailable_judge_does_not_block_
    the_write``. The fail-closed refusal is GONE: an unavailable judge
    (timeout | truncated | unparsable | llm_error) is decided by the
    DETERMINISTIC fallback, so the write proceeds in BOTH modes and is
    audited as a heuristic-fallback admission — distinguishable from an
    LLM acceptance by the marker, the NULL confidence and the envelope's
    ``admission`` token.
    """

    def test_an_unavailable_judge_admits_by_code_in_enforce_mode(
        self, tool_env, monkeypatch, fallback_counter
    ) -> None:
        """The write HAPPENS — decided by code, not by the LLM."""
        from daemon.services.pok_gate import POKGateUnavailable

        _enforce(monkeypatch, on=True)

        def _boom(**kwargs):
            raise POKGateUnavailable("timeout")

        monkeypatch.setattr(pok_tools, "judge_pok_write", _boom)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "fact-fail", "body": "the body", "reason": "the invariant"}
        )
        assert out["action"] == "created"
        assert out["admission"] == "heuristic-fallback"
        assert out["unavailable_reason"] == "timeout"
        rows = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert [r.slug for r in rows] == ["fact-fail"]
        # ...and it is AUDITED as a heuristic admission, NOT an LLM one.
        marker_rows = _marker_rows(tool_env)
        assert len(marker_rows) == 2
        assert {r.phase for r in marker_rows} == {"ADMISSION", "EXECUTION"}
        assert all(r.confidence is None for r in marker_rows)
        assert fallback_counter.get("timeout") == 1

    def test_in_shadow_an_unavailable_judge_admits_an_advisory_heuristic_verdict(
        self, tool_env, monkeypatch, fallback_counter
    ) -> None:
        """SHADOW: the write proceeds and the verdict is ADVISORY."""
        from daemon.services.pok_gate import POKGateUnavailable

        _enforce(monkeypatch, on=False)

        def _boom(**kwargs):
            raise POKGateUnavailable("timeout")

        monkeypatch.setattr(pok_tools, "judge_pok_write", _boom)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "fact-fail2", "body": "the body", "reason": "the invariant"}
        )
        assert out["action"] == "created"
        assert out["admission"] == "heuristic-fallback"
        # the SHADOW verdict refuses nothing (it is ADVISORY)
        shadow_verdict = pok_tools.build_heuristic_fallback_verdict(
            slug="fact-fail2",
            body="the body",
            reason="the invariant",
            unavailable_reason="timeout",
            enforcement_on=False,
        )
        assert shadow_verdict.advisory is True
        # the OLD verdict=None gap row is GONE — the ledger now records
        # WHAT the deterministic checks decided.
        assert not [
            r
            for r in _ledger(tool_env)
            if (r.judge_explanation or "").startswith("the judge was unavailable")
        ]
        assert len(_marker_rows(tool_env)) == 2


# ── the PART C deterministic fallback (the Emperor's ruling) ───────────────


class TestHeuristicFallback:
    """PART C — an unavailable LLM judge no longer fails the write
    closed: the write is decided by DETERMINISTIC CODE, audited as a
    distinguishable heuristic-fallback admission, and the upstream
    mechanical fences keep their teeth (they refuse BEFORE the gate).
    """

    @pytest.mark.parametrize("reason", UNAVAILABLE_REASONS)
    def test_an_unavailable_judge_admits_the_write_by_code(
        self, tool_env, monkeypatch, fallback_counter, caplog, reason
    ) -> None:
        """All FOUR unavailable reasons take the same code-logic path."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, reason)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "fact-fb", "body": "the body", "reason": "the invariant"}
        )
        # the write HAPPENED
        assert out["action"] == "created"
        active = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert [r.slug for r in active] == ["fact-fb"]
        # the envelope names the decision path AND the reason
        assert out["admission"] == "heuristic-fallback"
        assert out["unavailable_reason"] == reason
        # BOTH ledger rows carry the marker and a NULL confidence
        rows = _marker_rows(tool_env)
        assert len(rows) == 2
        assert {r.phase for r in rows} == {"ADMISSION", "EXECUTION"}
        assert all(r.confidence is None for r in rows)
        assert all(r.verdict == "ACCEPT" for r in rows)
        assert all(reason in (r.judge_explanation or "") for r in rows)
        # the counter moved for THIS reason
        assert fallback_counter.get(reason) == 1
        assert sum(fallback_counter.values()) == 1
        # the structured audit line
        audits = [
            r.getMessage()
            for r in caplog.records
            if "[pok_gate] heuristic-fallback decision" in r.getMessage()
        ]
        assert audits, "the fallback admission was not audited"
        assert "unavailable_reason=%s" % reason in audits[-1]
        assert "mode=enforce" in audits[-1]

    @pytest.mark.parametrize(
        "case",
        (
            "fence",
            "exact_dup",
            "supersede",
            "rename_absent",
            "shadow",
            "no_reason",
            "family_full",
            "active_cap",
        ),
    )
    def test_the_fallback_case_table(
        self, tool_env, monkeypatch, fallback_counter, case
    ) -> None:
        """The TABLE of fallback cases — every upstream deterministic
        fence keeps its teeth, and the fallback never widens them."""
        if case == "fence":
            # The R0 content fence refuses BEFORE the gate — the
            # fallback never gets to see a broken write.
            _enforce(monkeypatch, on=True)
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            out = tools[0].invoke(
                {"slug": "fb-fence", "body": "two\nlines", "reason": "the invariant"}
            )
            assert out["code"] == "pok_body_structural_token"
            assert fallback_counter == {}
            assert _marker_rows(tool_env) == []
            return

        if case == "exact_dup":
            # The exact-dup no-op short-circuits BEFORE the gate.
            _enforce(monkeypatch, on=True)
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            first = tools[0].invoke(
                {"slug": "fb-dup", "body": "the same body", "reason": "the invariant"}
            )
            assert first["action"] == "created"
            assert fallback_counter.get("timeout") == 1
            second = tools[0].invoke(
                {"slug": "fb-dup", "body": "the same body", "reason": "the invariant"}
            )
            assert second["action"] == "no-op"
            # the no-op reached NO gate — no second admission
            assert fallback_counter.get("timeout") == 1
            # and the no-op envelope carries NO admission marker
            assert "admission" not in second
            return

        if case == "supersede":
            # A supersede under the fallback: the prior flips superseded
            # (count-preserving) and the marker rides both rows.
            _enforce(monkeypatch, on=True)
            prior = self._seed_active(tool_env, "fb-sup", "the OLD body")
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            out = tools[0].invoke(
                {"slug": "fb-sup", "body": "the NEW body", "reason": "the invariant"}
            )
            assert out["action"] == "superseded"
            assert out["superseded_id"] == prior.id
            assert out["admission"] == "heuristic-fallback"
            repo = POKRepository(tool_env.engine)
            old = repo.get(prior.id)
            assert old.status == "superseded"
            active = repo.list_entries("p1", statuses=("active",))
            assert [r.slug for r in active] == ["fb-sup"]
            assert len(_marker_rows(tool_env)) == 2
            return

        if case == "rename_absent":
            # R-RET: the fallback carries NO rename proposal — a rename
            # stays an LLM/ASK-only act.
            verdict = pok_tools.build_heuristic_fallback_verdict(
                slug="zzz-99-placeholder",
                body="the body",
                reason="the invariant",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
            assert verdict.proposed_slug is None
            assert verdict.retrievability_flagged is False
            _enforce(monkeypatch, on=True)
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            out = tools[0].invoke(
                {
                    "slug": "zzz-99-placeholder",
                    "body": "the body",
                    "reason": "the invariant",
                }
            )
            assert out["action"] == "created"
            # the write lands under the REQUESTED slug — no rename, no
            # merge target.
            assert out["slug"] == "zzz-99-placeholder"
            assert all(r.target_slug is None for r in _marker_rows(tool_env))
            return

        if case == "shadow":
            # SHADOW: the write proceeds, the verdict is ADVISORY and the
            # ledger records what the deterministic checks decided.
            _enforce(monkeypatch, on=False)
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            out = tools[0].invoke(
                {"slug": "fb-shadow", "body": "the body", "reason": "the invariant"}
            )
            assert out["action"] == "created"
            assert out["admission"] == "heuristic-fallback"
            shadow_verdict = pok_tools.build_heuristic_fallback_verdict(
                slug="fb-shadow",
                body="the body",
                reason="the invariant",
                unavailable_reason="timeout",
                enforcement_on=False,
            )
            assert shadow_verdict.advisory is True
            assert len(_marker_rows(tool_env)) == 2
            return

        if case == "no_reason":
            # A missing reason is refused BEFORE the gate.
            _enforce(monkeypatch, on=True)
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            out = tools[0].invoke(
                {"slug": "fb-noreason", "body": "the body", "reason": "   "}
            )
            assert out["code"] == "pok_reason_required"
            assert fallback_counter == {}
            return

        if case == "family_full":
            # The family bound refuses BEFORE the gate.
            _enforce(monkeypatch, on=True)
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            for i in (1, 2, 3):
                ok = tools[0].invoke(
                    {
                        "slug": f"fb-fam-{i:02d}-m",
                        "body": f"member {i}",
                        "reason": "the invariant",
                    }
                )
                assert ok["action"] == "created"
            before = dict(fallback_counter)
            out = tools[0].invoke(
                {"slug": "fb-fam-04-m", "body": "the 4th", "reason": "the invariant"}
            )
            assert out["code"] == "pok_family_full"
            assert fallback_counter == before
            return

        # active_cap — the refuse-never-evict cap refuses BEFORE the gate.
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools_with_cap(tool_env, cap=1)
        first = tools[0].invoke(
            {"slug": "fb-cap-01", "body": "the first", "reason": "the invariant"}
        )
        assert first["action"] == "created"
        before = dict(fallback_counter)
        out = tools[0].invoke(
            {"slug": "fb-cap-02", "body": "the second", "reason": "the invariant"}
        )
        assert out["code"] == "pok_active_cap"
        assert fallback_counter == before

    def _seed_active(self, tool_env, slug: str, body: str):
        """Seed an ACTIVE prior row (the supersede leg's input)."""
        repo = POKRepository(tool_env.engine)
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
            content_sha256="sha-fb-prior",
            created_by_agent="developer",
        )
        repo.insert(row)
        return row

    def test_the_fallback_never_admits_a_broken_write(self, tool_env, monkeypatch) -> None:
        """The defensive re-verification: the fallback REFUSES a write
        whose slug / body / reason would not survive the mechanical
        fences — it never admits a broken write."""
        from daemon.services.pok_service import POKError

        with pytest.raises(POKError) as excinfo:
            pok_tools.build_heuristic_fallback_verdict(
                slug="Not Kebab Case",
                body="the body",
                reason="the invariant",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
        assert excinfo.value.code == "pok_slug_invalid"

        with pytest.raises(POKError) as excinfo:
            pok_tools.build_heuristic_fallback_verdict(
                slug="a" * 45,
                body="the body",
                reason="the invariant",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
        assert excinfo.value.code == "pok_slug_oversize"

        with pytest.raises(POKError) as excinfo:
            pok_tools.build_heuristic_fallback_verdict(
                slug="fact-fb",
                body="two\nlines",
                reason="the invariant",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
        assert excinfo.value.code == "pok_body_structural_token"

        with pytest.raises(POKError) as excinfo:
            pok_tools.build_heuristic_fallback_verdict(
                slug="fact-fb",
                body="the body",
                reason="  ",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
        assert excinfo.value.code == "pok_reason_required"

    def test_heuristic_fallback_unavailable_reason_invalid_direct(
        self, tool_env, monkeypatch
    ) -> None:
        """Item 1 (residual) — DIRECT: an invalid ``unavailable_reason``
        token raises the typed refusal and returns NO verdict."""
        from daemon.services.pok_service import POKError

        with pytest.raises(POKError) as excinfo:
            pok_tools.build_heuristic_fallback_verdict(
                slug="fact-fb",
                body="the body",
                reason="the invariant",
                unavailable_reason="bogus",
                enforcement_on=True,
            )
        assert excinfo.value.code == "pok_gate_unavailable_reason_invalid"

        # The decision logger validates too.
        with pytest.raises(POKError) as excinfo:
            pok_tools.record_heuristic_fallback_decision(
                project_id="p1",
                slug="fact-fb",
                unavailable_reason="bogus",
                mode="enforce",
            )
        assert excinfo.value.code == "pok_gate_unavailable_reason_invalid"

        # The commit-time increment helper validates too.
        with pytest.raises(POKError) as excinfo:
            pok_tools.increment_heuristic_fallback_counter("bogus")
        assert excinfo.value.code == "pok_gate_unavailable_reason_invalid"

    def test_heuristic_fallback_unavailable_reason_invalid_through_tool_path(
        self, tool_env, monkeypatch, fallback_counter
    ) -> None:
        """Item 1 (residual) — THROUGH THE TOOL PATH: a fake judge that
        raises ``POKGateUnavailable("bogus")`` → the fallback builder
        raises the typed POKError → it propagates to ``pok_upsert``'s
        ``except POKError`` → the typed error envelope carries the code;
        NO write happened, NO ledger row was written, counter unmoved."""
        from daemon.services.pok_gate import POKGateUnavailable
        from daemon.repositories.pok.repository import POKRepository

        _enforce(monkeypatch, on=True)

        def _boom(**kwargs):
            raise POKGateUnavailable("bogus")

        monkeypatch.setattr(pok_tools, "judge_pok_write", _boom)
        tools = _tools(tool_env)
        before_ledger = len(_ledger(tool_env))
        before_counter = dict(fallback_counter)
        out = tools[0].invoke(
            {"slug": "fact-fb", "body": "the body", "reason": "the invariant"}
        )
        assert out["code"] == "pok_gate_unavailable_reason_invalid"
        # NO write happened
        active = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert active == []
        # NO ledger row was written for the attempt
        assert len(_ledger(tool_env)) == before_ledger
        # counter UNMOVED
        assert fallback_counter == before_counter

    def test_a_near_duplicate_is_admitted_but_flagged(
        self, tool_env, monkeypatch, fallback_counter
    ) -> None:
        """Item 6(a) — a body similar-but-not-identical to an ACTIVE row
        (so the exact-dup no-op does NOT short-circuit) with the judge
        unavailable → admitted by the fallback AND flagged."""
        _enforce(monkeypatch, on=True)
        self._seed_active(tool_env, "prior-slug", "the deploy gate runs first")
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "fact-near",
                "body": "the deploy gate runs first-ish",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "created"
        assert out["admission"] == "heuristic-fallback"
        assert out["unavailable_reason"] == "timeout"
        rows = _marker_rows(tool_env)
        assert len(rows) == 2
        assert {r.phase for r in rows} == {"ADMISSION", "EXECUTION"}
        assert fallback_counter.get("timeout") == 1

    def test_slug_shape_refusal_surfaces_through_the_tool_path(
        self, tool_env, monkeypatch, fallback_counter
    ) -> None:
        """Item 6(b) — a bad-shape slug refused THROUGH THE TOOL PATH
        while the judge is unavailable: typed refusal, no write, no
        counter movement."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env)
        before = dict(fallback_counter)
        out = tools[0].invoke(
            {"slug": "Not Kebab", "body": "the body", "reason": "the invariant"}
        )
        assert out["code"] == "pok_slug_invalid"
        assert fallback_counter == before
        assert _marker_rows(tool_env) == []

    def test_oversize_slug_refusal_surfaces_through_the_tool_path(
        self, tool_env, monkeypatch, fallback_counter
    ) -> None:
        """Item 6(b) — a 45-char slug refused THROUGH THE TOOL PATH
        while the judge is unavailable: typed refusal, no write, no
        counter movement."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env)
        before = dict(fallback_counter)
        out = tools[0].invoke(
            {"slug": "a" * 45, "body": "the body", "reason": "the invariant"}
        )
        assert out["code"] == "pok_slug_oversize"
        assert fallback_counter == before
        assert _marker_rows(tool_env) == []

    def test_the_verdict_is_a_fresh_typed_admission(self) -> None:
        """The verdict shape: ACCEPT / family=reason / confidence NULL /
        model_alias=heuristic / rule_applied=heuristic-fallback / a FRESH
        gate_id / the marker on the explanation."""
        verdict = pok_tools.build_heuristic_fallback_verdict(
            slug="fact-fb",
            body="the body",
            reason="the invariant",
            unavailable_reason="truncated",
            enforcement_on=True,
        )
        assert verdict.verdict == "ACCEPT"
        assert verdict.family == "reason"
        assert verdict.confidence is None
        assert verdict.model_alias == "heuristic"
        assert verdict.rule_applied == "heuristic-fallback"
        assert verdict.unavailable_reason == "truncated"
        assert verdict.advisory is False
        assert verdict.gate_id
        assert verdict.explanation.startswith(FALLBACK_MARKER)
        assert "unavailable_reason=truncated" in verdict.explanation
        assert len(verdict.explanation) <= 400
        # a FRESH id per call (never a replay of the judge's answer)
        other = pok_tools.build_heuristic_fallback_verdict(
            slug="fact-fb",
            body="the body",
            reason="the invariant",
            unavailable_reason="truncated",
            enforcement_on=True,
        )
        assert other.gate_id != verdict.gate_id


# ── the curate-path ledger (T8.17) ─────────────────────────────────────────


class TestCurateLedger:
    def test_an_archive_emits_a_ledger_row_carrying_the_basis(self, tool_env) -> None:
        tools = _tools(tool_env, agent_id="leader")
        tools[0].invoke(
            {"slug": "fact-archive", "body": "the body", "reason": "the invariant"}
        )
        out = tools[2].invoke(
            {"slug": "fact-archive", "archived": True, "basis": "NOW-FALSE"}
        )
        assert out["action"] == "curated"
        rows = _ledger(tool_env)
        basis_rows = [r for r in rows if r.basis == "NOW-FALSE"]
        assert len(basis_rows) == 1
        assert basis_rows[0].candidate_slug == "fact-archive"


# ── the credential-shape scan (T8.18) ──────────────────────────────────────


class TestCredentialScan:
    def test_a_credential_shaped_reason_is_never_stored_raw(self, tool_env, monkeypatch) -> None:
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch, GateVerdict(verdict="ACCEPT", family="scope", gate_id="g-cred")
        )
        tools = _tools(tool_env)
        tools[0].invoke(
            {
                "slug": "fact-cred",
                "body": "the body",
                "reason": "the key is api_key=abcdefgh12345678 in the env",
            }
        )
        rows = _ledger(tool_env)
        assert rows
        for row in rows:
            assert "abcdefgh12345678" not in (row.reason or "")
            assert "abcdefgh12345678" not in (row.judge_explanation or "")


# ── the switch pins (T8.11 / phase11 T17) ─────────────────────────────────


class TestSwitchPins:
    def test_both_sibling_switches_default_off(self) -> None:
        from daemon.services.settings_service import MANAGED_KEYS

        semantic = MANAGED_KEYS["pok_gate.semantic_enforcement"]
        tightening = MANAGED_KEYS["pok_gate.softmax_tightening"]
        assert semantic.default is False
        assert tightening.default is False
        # DB-backed, NOT env: an env flip is a live config change.
        assert semantic.config_path is None
        assert tightening.config_path is None
        assert semantic.env_var == ""
        assert tightening.env_var == ""

    def test_the_merge_policy_defaults_to_ask_with_proposal(self) -> None:
        from daemon.services.settings_service import MANAGED_KEYS

        spec = MANAGED_KEYS["pok_gate.merge_policy"]
        assert spec.default == "ASK_WITH_PROPOSAL"
        assert set(spec.allowed_values) == {
            "ASK_WITH_PROPOSAL",
            "AUTO",
            "ASK_NO_PROPOSAL",
        }

    def test_the_alias_is_the_literal_purpose_id(self) -> None:
        from daemon.services.pok_gate import POK_GATE_DEFAULT_MODEL

        assert POK_GATE_DEFAULT_MODEL == "quick"


class TestMergePolicyDial:
    """Wave-2 code review W-1 (fixed in the Phase-12 addendum round):
    the F2 merge-policy dial is READ from the DB-backed settings row —
    the P1 ceremony must actually be able to move it.

    The read goes through the same seam the SIBLING switches use
    (``SettingsService.get_overrides()``, a fresh session each call),
    so a settings write is visible to the VERY NEXT call.
    """

    def _settings(self, tool_env):
        from daemon.services.settings_service import SettingsService

        return SettingsService(engine=tool_env.engine)

    def test_an_absent_row_reads_as_the_default(self, tool_env) -> None:
        assert pok_tools.merge_policy_override(tool_env.engine) == (
            "ASK_WITH_PROPOSAL"
        )

    def test_a_set_row_is_read_non_default_and_default(self, tool_env) -> None:
        settings = self._settings(tool_env)
        # A NON-default value: the AUTO branch becomes reachable.
        settings.set_override("pok_gate.merge_policy", "AUTO")
        assert pok_tools.merge_policy_override(tool_env.engine) == "AUTO"
        # The DEFAULT value, set EXPLICITLY as a row: the read returns
        # the ROW value (not merely the fallback).
        settings.set_override("pok_gate.merge_policy", "ASK_WITH_PROPOSAL")
        assert (
            pok_tools.merge_policy_override(tool_env.engine) == "ASK_WITH_PROPOSAL"
        )

    def test_a_settings_write_is_visible_to_the_next_call(self, tool_env) -> None:
        """No staleness: the dial is read PER CALL (never cached across
        a settings write) — a ceremony flip moves the very next write."""
        settings = self._settings(tool_env)
        settings.set_override("pok_gate.merge_policy", "AUTO")
        assert pok_tools.merge_policy_override(tool_env.engine) == "AUTO"
        # Flip it back through the settings surface — the next read sees it.
        settings.set_override("pok_gate.merge_policy", "ASK_NO_PROPOSAL")
        assert pok_tools.merge_policy_override(tool_env.engine) == (
            "ASK_NO_PROPOSAL"
        )
        settings.clear_override("pok_gate.merge_policy")
        assert pok_tools.merge_policy_override(tool_env.engine) == (
            "ASK_WITH_PROPOSAL"
        )

    def test_no_engine_reads_as_the_default(self) -> None:
        assert pok_tools.merge_policy_override(None) == "ASK_WITH_PROPOSAL"
        assert pok_tools.merge_policy_override() == "ASK_WITH_PROPOSAL"

    def test_an_invalid_row_value_falls_back_to_the_default(
        self, tool_env
    ) -> None:
        """Belt-and-braces: a raw bogus row (bypassing the validating
        write path) never reaches the policy decision."""
        from sqlmodel import Session

        with Session(tool_env.engine) as session:
            session.merge(
                AppSetting(
                    key="pok_gate.merge_policy",
                    value_json='"NOT_A_POLICY"',
                    value_type="str",
                    updated_at="2026-11-24T00:00:00+00:00",
                )
            )
            session.commit()
        assert pok_tools.merge_policy_override(tool_env.engine) == (
            "ASK_WITH_PROPOSAL"
        )

    def test_the_dial_moves_the_merge_behavior_auto_executes(
        self, tool_env, monkeypatch
    ) -> None:
        """END-TO-END: with the dial at AUTO, a delta MERGE executes
        WITHOUT a confirmation round-trip (the previously unreachable
        branch — the W-1 defect)."""
        _enforce(monkeypatch)
        TestMergeLegs()._seed_target(tool_env)
        self._settings(tool_env).set_override("pok_gate.merge_policy", "AUTO")
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-w1-auto",
                target_slug="target-01",
                merge_kind="delta",
                proposed_body="the target row body plus the nuance",
                proposed_body_sha256="deadbeef",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "new-auto", "body": "the same fact", "reason": "the invariant"}
        )
        assert out["action"] == "merged"
        assert out["executed"] is True
        rows = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert len(rows) == 1
        assert rows[0].slug == "target-01"
        assert rows[0].body == "the target row body plus the nuance"


# ── the tool-registration pin (phase11 T11) ────────────────────────────────


class TestToolRegistration:
    def test_pok_gate_answer_is_in_known_tool_names(self) -> None:
        from daemon.tools._tool_registry import KNOWN_TOOL_NAMES

        assert "pok_gate_answer" in KNOWN_TOOL_NAMES
        # The census tool joined the surface in Wave 2 Phase 9 (T9.1):
        # 270 → 271 (the T8.5 pin's 270 + the census tool). The Ari Room
        # working-tags verb then took it to 272.
        assert "pok_census" in KNOWN_TOOL_NAMES
        assert len(KNOWN_TOOL_NAMES) == 272

    def test_the_registry_has_no_drift(self) -> None:
        from daemon.tools._tool_registry import (
            KNOWN_TOOL_NAMES,
            discover_source_only_tool_names,
        )

        source = discover_source_only_tool_names()
        assert source == set(KNOWN_TOOL_NAMES)

    def test_the_answer_tool_is_built_by_the_factory(self, tool_env) -> None:
        tools = _tools(tool_env)
        assert tools[3].name == "pok_gate_answer"
        assert "gate_id" in (tools[3].args_schema.model_fields)


# ── the fork pins: the cache and the answer shape ─────────────────────────


class TestForkPins:
    def test_the_cached_ask_replays_as_ask_with_a_fresh_gate_id(self) -> None:
        """T13 — a cached ASK never becomes an accept."""
        from daemon.services.pok_gate import VerdictCache, judge_pok_write

        cache = VerdictCache()
        payload = json.dumps(
            {
                "verdict": "ASK",
                "family": "reason",
                "explanation": "unclear",
                "alternative": None,
                "confidence": 0.9,
                "question": "which invariant?",
            }
        )
        calls = []

        def _llm(prompt):
            calls.append(prompt)
            return payload

        first = judge_pok_write(
            project_id="p1",
            project_name="proj",
            slug="s",
            body="b",
            reason="r",
            rows=[],
            mode="llm",
            is_production=False,
            llm_call=_llm,
            cache=cache,
        )
        second = judge_pok_write(
            project_id="p1",
            project_name="proj",
            slug="s",
            body="b",
            reason="r",
            rows=[],
            mode="llm",
            is_production=False,
            llm_call=_llm,
            cache=cache,
        )
        assert second.verdict == "ASK"
        assert second.gate_id != first.gate_id
        assert len(calls) == 1

    def test_the_upsert_tool_carries_no_answer_field(self, tool_env) -> None:
        """T11 — the G2 shape must not creep back: there is NO
        answer-field branch inside pok_upsert. The answer path is the
        DEDICATED tool."""
        tools = _tools(tool_env)
        fields = set(tools[0].args_schema.model_fields)
        assert "answer" not in fields
        assert "gate_id" not in fields

    def test_the_answer_tool_carries_no_body_field(self, tool_env) -> None:
        """T11 — the G1 shape: the answer carries NO body."""
        tools = _tools(tool_env)
        fields = set(tools[3].args_schema.model_fields)
        assert fields == {"gate_id", "answer", "project_id"}

# ── the post-gate pinned refusal (FINAL EVIDENCE NODE) ──────────────────────


class TestPostGatePinnedRefusal:
    def test_a_post_gate_pinned_refusal_keeps_the_counter_unmoved_while_the_decision_line_fires(
        self, tool_env, monkeypatch, fallback_counter, caplog
    ) -> None:
        """The MISSING proof: a pinned target refuses AFTER the gate slot,
        so the fallback DECIDES (decision line fires) but the counter
        stays UNMOVED (no commit)."""
        import logging

        _enforce(monkeypatch, on=True)
        TestMergeLegs()._seed_target(tool_env, pinned=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env, agent_id="developer")

        before_ledger = len(_ledger(tool_env))
        before_counter = dict(fallback_counter)
        active_before = POKRepository(tool_env.engine).list_entries(
            "p1", statuses=("active",)
        )
        prior_body = active_before[0].body

        with caplog.at_level(logging.WARNING):
            out = tools[0].invoke(
                {
                    "slug": "target-01",
                    "body": "the new differing body",
                    "reason": "the invariant",
                }
            )

        # (a) typed refusal envelope
        assert out["code"] == "pok_pinned_requires_curator"
        # (b) counter unmoved (reason key absent/unchanged)
        assert fallback_counter == before_counter
        assert pok_tools.heuristic_fallback_counts() == before_counter
        # (c) the DECISION line fired, carrying the reason
        audits = [
            r.getMessage()
            for r in caplog.records
            if "[pok_gate] heuristic-fallback decision" in r.getMessage()
        ]
        assert audits, "the fallback decision line did not fire"
        assert "unavailable_reason=timeout" in audits[-1]
        # (d) no write happened: pinned prior still active, original body
        active_after = POKRepository(tool_env.engine).list_entries(
            "p1", statuses=("active",)
        )
        assert len(active_after) == len(active_before)
        assert active_after[0].body == prior_body
        # (e) no ledger row appended for this attempt
        assert len(_ledger(tool_env)) == before_ledger
