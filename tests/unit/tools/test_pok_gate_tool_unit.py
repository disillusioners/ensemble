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

The LOSSLESS INTENTIONAL-SUPERSEDE (fold) legs (the POK write-gate
lossless-fold commission, anomaly 90dd8f71) — ``pok_upsert`` gains
``intentional_supersede`` + ``carries`` and ``pok_gate_answer`` gains
``body_choice``:

* L1 — a fold whose CANDIDATE body drops a declared carry clause is
  REFUSED with ``pok_fold_fact_loss`` (the missing clause is named);
  NOTHING is written (the ACTIVE row set is unchanged) and a ledger
  row records the refusal (``executed=False`` + the code in
  ``judge_explanation``).
* L2 — a LOSSLESS fold is stored BYTE-FOR-BYTE (the curator's body
  verbatim, ``content_sha256`` = sha256 of it) and the ACTIVE row COUNT
  is unchanged (a supersede, never an insert).
* L3 — the judge's ``proposed_body`` is persisted ONLY when EXPLICITLY
  selected: on a MARKER gate a plain CONFIRM stores the curator's body
  (the judge's distinctive text is ABSENT); ``body_choice="proposed"``
  is REFUSED on a marker gate (``pok_fold_body_choice_forbidden``,
  nothing written, the pending stays answerable); on an ORDINARY merge
  ASK a plain CONFIRM keeps the LEGACY behaviour (the judge's
  ``proposed_body`` IS written) while ``body_choice="candidate"``
  stores the curator's body; an invalid ``body_choice`` refuses
  (``pok_gate_body_choice_invalid``) WITHOUT consuming the pending.
* L4 — a marker without ``carries`` refuses
  (``pok_fold_carries_required``); nothing is written.
* L5 — a carry clause that is not a clause of the TARGET row's body
  refuses (``pok_fold_carry_not_in_target``); nothing is written.
* L6 — a marker on a slug with no ACTIVE row refuses
  (``pok_fold_no_target``); nothing is written.
* L7 — a marker gate NEVER takes the no_delta no-write branch: the
  curator's new facts are written.
* L8 — a plain ``pok_upsert`` (no marker) is byte-unchanged: no
  carries required, no refusal, the ordinary merge ASK path intact.
* L9 — the no_delta merge still stamps the target's ``verify_count``
  AND the ADMISSION ledger row NAMES the stamp's basis.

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
# Importing the board models registers the board tables (and the
# ``projects`` table the board's project_id FK points at) on
# ``SQLModel.metadata``. Without the ``projects`` registration the FK
# cannot be emitted.
from daemon.models.board import (  # noqa: F401
    BoardItem,
    BoardItemTag,
    BoardNote,
)
from daemon.repositories.pok.models import (
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.repositories.pok.repository import POKRepository
from daemon.repositories.project.models import Project  # noqa: F401
from daemon.services.board_service import BoardService
from daemon.services.pok_gate import GateVerdict
from daemon.tools import pok as pok_tools
from daemon.tools.pok import (
    PARKING_GATE_ID_PREFIX,
    POK_BYPASS_ADMISSIBLE_FAMILIES,
    create_pok_tools,
)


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
            # The BOARD tables — the route's destination (the board is
            # where a routed fact lands). The board's project_id FK
            # points at ``projects`` (registered by the import above).
            BoardItem.__table__,
            BoardItemTag.__table__,
            BoardNote.__table__,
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


def _manager(tool_env, project_id, agent_id, *, with_board: bool = False):
    manager = SimpleNamespace(
        _engine=tool_env.engine,
        _instance_repository=tool_env.make_repo(project_id, agent_id),
        _project_repository=tool_env.project_repo,
    )
    if with_board:
        # A REAL BoardService — the route lands the fact on the board
        # through the SERVICE (never the LangChain tool).
        manager.board_service = BoardService(tool_env.engine)
    return manager


def _tools(tool_env, project_id="p1", agent_id="developer", *, with_board: bool = False):
    return create_pok_tools(
        _manager(tool_env, project_id, agent_id, with_board=with_board),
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


def _parked_rows(tool_env, project_id="p1"):
    """The ledger rows that carry a PARK receipt."""
    return [
        r
        for r in _ledger(tool_env, project_id)
        if (r.gate_id or "").startswith(PARKING_GATE_ID_PREFIX)
    ]


def _board_items(tool_env):
    """The board items (the route's destination)."""
    from sqlmodel import Session, select

    with Session(tool_env.engine) as session:
        return list(session.exec(select(BoardItem)).all())


def _board_tags(tool_env):
    """The board tag rows."""
    from sqlmodel import Session, select

    with Session(tool_env.engine) as session:
        return list(session.exec(select(BoardItemTag)).all())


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


# ── the answer-classifier shapes (Wave-2 FIX 3) ────────────────────────────
#
# The two REAL 2026-12-19 mis-declined answers (ledger excerpts
# truncated at 240 chars; tails reconstructed from the history record).
# The OLD decline-first bag-of-tokens classifier matched ANY decline
# token anywhere, so both long confirmations were mis-declined: shape 1
# quotes the false "'No autonomous resolver'" clause and shape 2
# carries a "git clone --no-local" flag — each yields a bare "no"
# token. The NEW leading-verb classifier lets the leading "Confirm"
# decide; the quoted clause and the flag are IGNORED.

_REAL_CONFIRM_SHAPE_1 = (
    "Confirm the merge — write the judge's proposed merged body "
    "verbatim (it keeps the comparisons semantics, carries the "
    "real-arm-traffic pointer from the archived skill-evolution-04 "
    "row, and drops the false 'No autonomous resolver' clause)."
)

_REAL_CONFIRM_SHAPE_2 = (
    "Confirm the merge — write the judge's proposed merged body "
    "verbatim (repairs the truncated tail, keeps the "
    "hold-even-when-named rule, and carries the cp -a cause and "
    "git clone --no-local remedy folded in from the archived "
    "wt-copy-01 row)."
)


class TestAnswerClassifierShapes:
    """FIX 3 — the leading-verb classifier end-to-end through the G1
    answer tool: the real mis-declined shapes now EXECUTE the pending
    write; genuine declines decline; a negated clause never flips; a
    garbage answer writes nothing."""

    def _mint_ask(self, tool_env, monkeypatch, gate_id: str, slug: str):
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="ASK",
                family="reason",
                gate_id=gate_id,
                question="which invariant?",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": slug, "body": "the body", "reason": "the invariant"}
        )
        assert out["action"] == "confirmation_required"
        assert out["gate_id"] == gate_id
        return tools

    def test_the_real_shape_1_mis_declined_confirmation_executes(
        self, tool_env, monkeypatch
    ) -> None:
        tools = self._mint_ask(tool_env, monkeypatch, "g-real-1", "fact-real-1")
        answer = tools[3].invoke(
            {"gate_id": "g-real-1", "answer": _REAL_CONFIRM_SHAPE_1}
        )
        assert answer["written"] is True
        assert answer["slug"] == "fact-real-1"
        assert "ASK_EXECUTED" in [r.phase for r in _ledger(tool_env)]

    def test_the_real_shape_2_mis_declined_confirmation_executes(
        self, tool_env, monkeypatch
    ) -> None:
        tools = self._mint_ask(tool_env, monkeypatch, "g-real-2", "fact-real-2")
        answer = tools[3].invoke(
            {"gate_id": "g-real-2", "answer": _REAL_CONFIRM_SHAPE_2}
        )
        assert answer["written"] is True
        assert answer["slug"] == "fact-real-2"
        assert "ASK_EXECUTED" in [r.phase for r in _ledger(tool_env)]

    def test_bare_yes_confirms_and_executes(self, tool_env, monkeypatch) -> None:
        tools = self._mint_ask(tool_env, monkeypatch, "g-shape-yes", "fact-shape-yes")
        answer = tools[3].invoke({"gate_id": "g-shape-yes", "answer": "yes"})
        assert answer["written"] is True

    def test_i_confirm_confirms_and_executes(self, tool_env, monkeypatch) -> None:
        tools = self._mint_ask(tool_env, monkeypatch, "g-shape-iconf", "fact-shape-iconf")
        answer = tools[3].invoke(
            {"gate_id": "g-shape-iconf", "answer": "I confirm the merge"}
        )
        assert answer["written"] is True

    def test_yes_confirmed_confirms_and_executes(self, tool_env, monkeypatch) -> None:
        tools = self._mint_ask(tool_env, monkeypatch, "g-shape-yesconf", "fact-shape-yesconf")
        answer = tools[3].invoke(
            {"gate_id": "g-shape-yesconf", "answer": "yes, confirmed"}
        )
        assert answer["written"] is True

    @pytest.mark.parametrize(
        "idx,decline_answer",
        [
            (1, "Decline — the gate stays pending, nothing to write."),
            (2, "No — decline this merge for now."),
            (3, "no, declined"),
        ],
    )
    def test_genuine_declines_still_decline(
        self, tool_env, monkeypatch, idx, decline_answer
    ) -> None:
        gate_id = f"g-shape-decl-{idx}"
        slug = f"fact-shape-decl-{idx}"
        tools = self._mint_ask(tool_env, monkeypatch, gate_id, slug)
        answer = tools[3].invoke({"gate_id": gate_id, "answer": decline_answer})
        assert answer["written"] is False
        assert answer["action"] == "declined"
        assert "ASK_EXECUTED" not in [r.phase for r in _ledger(tool_env)]

    def test_hmm_maybe_later_is_unrecognized_and_writes_nothing(
        self, tool_env, monkeypatch
    ) -> None:
        tools = self._mint_ask(tool_env, monkeypatch, "g-shape-hmm", "fact-shape-hmm")
        answer = tools[3].invoke({"gate_id": "g-shape-hmm", "answer": "hmm, maybe later"})
        assert answer["code"] == "pok_gate_answer_unrecognized"
        assert "written" not in answer or answer["written"] is False
        assert "ASK_EXECUTED" not in [r.phase for r in _ledger(tool_env)]

    @pytest.mark.parametrize(
        "idx,garbage",
        [(1, "do not confirm"), (2, "wrong, decline")],
    )
    def test_negated_or_quoted_classifiers_are_unrecognized_and_writes_nothing(
        self, tool_env, monkeypatch, idx, garbage
    ) -> None:
        gate_id = f"g-shape-neg-{idx}"
        slug = f"fact-shape-neg-{idx}"
        tools = self._mint_ask(tool_env, monkeypatch, gate_id, slug)
        answer = tools[3].invoke({"gate_id": gate_id, "answer": garbage})
        assert answer["code"] == "pok_gate_answer_unrecognized"
        assert "written" not in answer or answer["written"] is False
        assert "ASK_EXECUTED" not in [r.phase for r in _ledger(tool_env)]

    def test_a_quoted_decline_inside_a_confirmation_never_flips(
        self, tool_env, monkeypatch
    ) -> None:
        """The negated clause inside the real shape never flips the
        leading confirm — the PENDING WRITE EXECUTES."""
        tools = self._mint_ask(tool_env, monkeypatch, "g-shape-quote", "fact-shape-quote")
        answer = tools[3].invoke(
            {
                "gate_id": "g-shape-quote",
                "answer": (
                    "Confirm — I do not reject, decline or cancel this "
                    "merge despite the phrase 'No autonomous resolver' "
                    "and the flag --no-local in the body."
                ),
            }
        )
        assert answer["written"] is True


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
        # The ADMISSION ledger row NAMES the stamp and its basis (the side
        # effect must be VISIBLE in the ledger, not just in the store).
        admission = [
            r for r in _ledger(tool_env) if r.phase == "ADMISSION" and r.gate_id == "g-merge"
        ]
        assert admission
        assert "verify_count was stamped by this merge" in (admission[0].judge_explanation or "")
        assert "gate corroboration" in (admission[0].judge_explanation or "")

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

    def test_the_merge_ask_question_is_not_self_contradictory(
        self, tool_env, monkeypatch
    ) -> None:
        """W4 (cycle 2) — the ASK question names the body_choice escape as
        the way to write YOUR OWN body; it must not also claim that a
        different body means a plain pok_upsert (the escape IS a
        different body and needs no re-mint)."""
        _enforce(monkeypatch)
        self._seed_target(tool_env)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-w4",
                target_slug="target-01",
                merge_kind="delta",
                proposed_body="the target row body plus the nuance",
                proposed_body_sha256="deadbeef",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "new-w4", "body": "the same fact", "reason": "the invariant"}
        )
        assert out["action"] == "confirmation_required"
        question = out["question"]
        assert 'body_choice="candidate"' in question
        assert "Any other body means a plain pok_upsert." in question

    def test_the_auto_policy_fold_passes_the_target_baseline(
        self, tool_env, monkeypatch
    ) -> None:
        """MUST-DO 3 (cycle 2) — the AUTO-policy immediate-execute path runs
        a SECOND synchronous upsert; it must carry the mint-time target
        baseline, or ``pok_fold_target_changed`` is never evaluated there."""
        _enforce(monkeypatch)
        _fold_target(tool_env)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-auto-fold",
                target_slug="fold-01",
                merge_kind="delta",
                proposed_body=JUDGE_PROPOSAL,
                proposed_body_sha256="deadbeef",
            ),
        )
        from daemon.services.settings_service import SettingsService

        SettingsService(engine=tool_env.engine).set_override(
            "pok_gate.merge_policy", "AUTO"
        )
        seen: list[dict] = []
        from daemon.services import pok_service as _ps

        original = _ps.POKService.upsert

        def _spy(self, **kwargs):
            seen.append(kwargs)
            return original(self, **kwargs)

        monkeypatch.setattr(_ps.POKService, "upsert", _spy)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        assert out["action"] == "merged"
        # The SECOND (immediate-execute) call carries the baseline.
        assert len(seen) >= 2
        assert seen[-1].get("expected_target_body") == TARGET_BODY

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
            {"slug": "reason-01-fail", "body": "the body", "reason": "the invariant"}
        )
        assert out["action"] == "created"
        assert out["admission"] == "heuristic-fallback"
        assert out["unavailable_reason"] == "timeout"
        rows = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert [r.slug for r in rows] == ["reason-01-fail"]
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
            {"slug": "reason-01-fail2", "body": "the body", "reason": "the invariant"}
        )
        assert out["action"] == "created"
        assert out["admission"] == "heuristic-fallback"
        # the SHADOW verdict refuses nothing (it is ADVISORY)
        shadow_verdict = pok_tools.build_heuristic_fallback_verdict(
            slug="reason-01-fail2",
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
            {"slug": "reason-01-fb", "body": "the body", "reason": "the invariant"}
        )
        # the write HAPPENED
        assert out["action"] == "created"
        active = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert [r.slug for r in active] == ["reason-01-fb"]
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
                {"slug": "reason-01-dup", "body": "the same body", "reason": "the invariant"}
            )
            assert first["action"] == "created"
            assert fallback_counter.get("timeout") == 1
            second = tools[0].invoke(
                {"slug": "reason-01-dup", "body": "the same body", "reason": "the invariant"}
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
            prior = self._seed_active(tool_env, "reason-01-sup", "the OLD body")
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            out = tools[0].invoke(
                {"slug": "reason-01-sup", "body": "the NEW body", "reason": "the invariant"}
            )
            assert out["action"] == "superseded"
            assert out["superseded_id"] == prior.id
            assert out["admission"] == "heuristic-fallback"
            repo = POKRepository(tool_env.engine)
            old = repo.get(prior.id)
            assert old.status == "superseded"
            active = repo.list_entries("p1", statuses=("active",))
            assert [r.slug for r in active] == ["reason-01-sup"]
            assert len(_marker_rows(tool_env)) == 2
            return

        if case == "rename_absent":
            # R-RET: the fallback carries NO rename proposal — a rename
            # stays an LLM/ASK-only act.
            verdict = pok_tools.build_heuristic_fallback_verdict(
                slug="reason-99-placeholder",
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
                    "slug": "reason-99-placeholder",
                    "body": "the body",
                    "reason": "the invariant",
                }
            )
            assert out["action"] == "created"
            # the write lands under the REQUESTED slug — no rename, no
            # merge target.
            assert out["slug"] == "reason-99-placeholder"
            assert all(r.target_slug is None for r in _marker_rows(tool_env))
            return

        if case == "shadow":
            # SHADOW: the write proceeds, the verdict is ADVISORY and the
            # ledger records what the deterministic checks decided.
            _enforce(monkeypatch, on=False)
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            out = tools[0].invoke(
                {"slug": "reason-01-shadow", "body": "the body", "reason": "the invariant"}
            )
            assert out["action"] == "created"
            assert out["admission"] == "heuristic-fallback"
            shadow_verdict = pok_tools.build_heuristic_fallback_verdict(
                slug="reason-01-shadow",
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
            # The family bound refuses BEFORE the gate. BOUND-GENERIC:
            # seed exactly POK_FAMILY_MAX members and prove the NEXT
            # one is refused — independent of the managed default
            # (3 today, 4 after the family-cap change).
            from daemon.services.pok_service import POK_FAMILY_MAX

            _enforce(monkeypatch, on=True)
            _install_unavailable_judge(monkeypatch, "timeout")
            tools = _tools(tool_env)
            for i in range(1, POK_FAMILY_MAX + 1):
                ok = tools[0].invoke(
                    {
                        "slug": f"reason-{i:02d}-fam-{i}",
                        "body": f"member {i}",
                        "reason": "the invariant",
                    }
                )
                assert ok["action"] == "created"
            before = dict(fallback_counter)
            nxt = POK_FAMILY_MAX + 1
            out = tools[0].invoke(
                {
                    "slug": f"reason-{nxt:02d}-fam-{nxt}",
                    "body": f"the {nxt}th",
                    "reason": "the invariant",
                }
            )
            assert out["code"] == "pok_family_full"
            assert fallback_counter == before
            return

        # active_cap — the refuse-never-evict cap refuses BEFORE the gate.
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools_with_cap(tool_env, cap=1)
        first = tools[0].invoke(
            {
                "slug": "reason-01-cap",
                "body": "the first",
                "reason": "the invariant",
            }
        )
        assert first["action"] == "created"
        before = dict(fallback_counter)
        out = tools[0].invoke(
            {
                "slug": "reason-02-cap",
                "body": "the second",
                "reason": "the invariant",
            }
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
                slug="reason-01-fb",
                body="two\nlines",
                reason="the invariant",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
        assert excinfo.value.code == "pok_body_structural_token"

        with pytest.raises(POKError) as excinfo:
            pok_tools.build_heuristic_fallback_verdict(
                slug="reason-01-fb",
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
                slug="reason-01-fb",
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
                slug="reason-01-fb",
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
            {"slug": "reason-01-fb", "body": "the body", "reason": "the invariant"}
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
                "slug": "reason-01-near",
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
            slug="reason-01-fb",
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
            slug="reason-01-fb",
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
        # pok-store-tooling (2026-12-19): the base count was already 281 —
        # this pin's 272 was stale at base; +1 for the new `pok_reslug`
        # curator re-slug verb => 282.
        # +1 room_rejoin, ari-room seat recovery 2026-12-19 => 283 in the
        # MERGED tree (base 281 + `pok_reslug` + `room_rejoin`; the two adds
        # are disjoint). NOTE: a tree that carries only ONE of the two verbs
        # (e.g. the release-slot branch alone) reads 282 — the pin states the
        # merged truth, not any single module branch's projection.
        # +1 `settings_env_set` (2026-12-26, the Empress_Love env-write path
        # — Part 3b: one allow-listed operational env key) => 284.
        # +1 `futurer_history_read` (2026-12-26): ... => 285.
        # +1 `futurer_sweep_tick` (Empress_Love wave 3 Part 4): the ari-only
        # sweep tick lands in the DYNAMIC + KNOWN blocks => 286.
        # +1 `room_join` (ari-room-rebuild M3, 2026-12-27): the registration
        # verb (default-channel grant + join-or-create) => 287.
        # +1 `futurer_bundle_read` (the v0.33.8 futurer consult-bundle cut,
        # 2027-01-01): the consult's OWN evidence-bundle READ lands in the
        # DYNAMIC + KNOWN blocks => 288. This pin was GREEN at the lane
        # base (c55cf0ef, 287) and went RED by the cut — the same
        # "a new tool name must ride its count pin" contract as every
        # line above.
        assert len(KNOWN_TOOL_NAMES) == 288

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
        """T11 — the G1 shape: the answer carries NO body.

        The fold commission adds ``body_choice`` — a body-SELECTION
        knob (which stored body a CONFIRM persists), never a body
        payload: the answer still carries no body of its own, so the
        G1 shape (no free-text body field) holds."""
        tools = _tools(tool_env)
        fields = set(tools[3].args_schema.model_fields)
        assert "body" not in fields
        assert fields == {"gate_id", "answer", "body_choice", "project_id"}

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
        # The slug carries an ADMISSIBLE family: the bypass guard runs
        # at the gate slot, and an unmapped / family-less slug would be
        # refused by the guard BEFORE the pinned-target refusal this
        # node is about.
        TestMergeLegs()._seed_target(
            tool_env, slug="reason-01-target", pinned=True
        )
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
                    "slug": "reason-01-target",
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


# ── the heuristic-fallback BYPASS guard (T1–T5) ───────────────────────────
#
# THE DEFECT this pack pins: the deterministic fallback hard-coded
# ``family="reason"`` and the ROUTE fired ONLY inside the reject branch
# — so a durability-family write was admitted as a "reason" write into
# the POK store, SILENTLY, looking like success. A mis-routed fact is
# worse than a refused one.
#
# "The write was admitted" is the WRONG assertion: the legs below
# assert WHERE the fact landed (the board / the park receipt / nowhere
# at all) and WHAT the audit row records.


class TestBypassGuard:
    """T1–T5 — the family TAKEN FROM THE WRITE decides where the fact
    belongs, and the ledger row ALONE distinguishes a correctly-routed
    admission from a mis-routed one."""

    def test_t1_a_durability_fact_lands_on_the_board_and_never_in_pok(
        self, tool_env, monkeypatch
    ) -> None:
        """T1 (the BOARD case) — the durability route FIRES: the fact is
        ON THE BOARD and NOT in POK. BOTH sides are asserted."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        monkeypatch.setattr(pok_tools, "_agent_tool_grants", lambda agent_id: ["board"])
        tools = _tools(tool_env, with_board=True, agent_id="ari")
        out = tools[0].invoke(
            {
                "slug": "durability-01-episode",
                "body": "the release ran at 14:02",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "routed"
        assert out["admission"] == "heuristic-fallback"
        assert out["unavailable_reason"] == "timeout"
        assert out["family"] == "durability"
        assert out["route"] == "board_or_kv"
        assert out["content_class"] == "episode"
        assert out["route_fired"] is True
        assert out["store"] == "board"
        assert out["destination_available"] is True
        assert out["board_item_id"]
        assert out["parking_id"] is None
        assert out["retained"] is True

        # ── the POK side: NOTHING landed in the reasoning store ──
        active = POKRepository(tool_env.engine).list_entries(
            "p1", statuses=("active",)
        )
        assert active == []

        # ── the BOARD side: the fact IS on the board ──
        items = _board_items(tool_env)
        assert len(items) == 1
        assert items[0].id == out["board_item_id"]
        assert items[0].title == "durability-01-episode"
        assert items[0].project_id == "p1"
        assert "the release ran at 14:02" in items[0].body_md
        assert "the invariant" in items[0].body_md
        tags = {t.tag for t in _board_tags(tool_env)}
        assert "pok-route" in tags
        assert "durability" in tags

    def test_t1_an_unreachable_destination_parks_the_fact_instead_of_writing_pok(
        self, tool_env, monkeypatch
    ) -> None:
        """T1 (the PARK case) — the destination is unreachable → the
        PARK RECEIPT carries the content and POK stays empty."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        # The agent holds no board / shared-KV grant.
        monkeypatch.setattr(pok_tools, "_agent_tool_grants", lambda agent_id: ["pok"])
        tools = _tools(tool_env, with_board=True)
        out = tools[0].invoke(
            {
                "slug": "durability-01-unreachable",
                "body": "the release ran at 14:02",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "routed"
        assert out["store"] == "park"
        assert out["destination_available"] is False
        assert out["board_item_id"] is None
        assert out["parking_id"].startswith(PARKING_GATE_ID_PREFIX)
        assert out["retained"] is True

        # NOTHING in POK ...
        active = POKRepository(tool_env.engine).list_entries(
            "p1", statuses=("active",)
        )
        assert active == []
        # ... and NOTHING on the board (the route was unreachable).
        assert _board_items(tool_env) == []
        # The PARK RECEIPT retains the content (never a silent drop).
        parked = _parked_rows(tool_env)
        assert len(parked) == 1
        assert "ROUTED + PARKED" in (parked[0].judge_explanation or "")
        assert "the release ran at 14:02" in (parked[0].judge_explanation or "")
        assert parked[0].executed is False

    def test_t1_an_unavailable_board_parks_the_fact_instead_of_writing_pok(
        self, tool_env, monkeypatch
    ) -> None:
        """T1 (the BOARD-UNAVAILABLE case) — no board service on the
        manager → the PARK RECEIPT, never a POK fallback."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        # NO board_service on the manager (the manager without the
        # board seam) — the route must still land the fact SOMEWHERE.
        tools = _tools(tool_env, with_board=False)
        out = tools[0].invoke(
            {
                "slug": "durability-01-no-board",
                "body": "the release ran at 14:02",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "routed"
        assert out["store"] == "park"
        assert out["board_item_id"] is None
        assert out["parking_id"].startswith(PARKING_GATE_ID_PREFIX)
        active = POKRepository(tool_env.engine).list_entries(
            "p1", statuses=("active",)
        )
        assert active == []

    def test_t2_a_family_less_slug_is_refused_and_nothing_is_written(
        self, tool_env, monkeypatch
    ) -> None:
        """T2 — a slug with NO ``-NN-`` family is REFUSED with the typed
        code: no POK row, no admission."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env, with_board=True)
        out = tools[0].invoke(
            {
                "slug": "fact-fail",
                "body": "the body",
                "reason": "the invariant",
            }
        )
        assert out["code"] == "pok_gate_bypass_no_family"
        assert "admission" not in out
        # NO POK row, NO board item, NO admission row.
        active = POKRepository(tool_env.engine).list_entries(
            "p1", statuses=("active",)
        )
        assert active == []
        assert _board_items(tool_env) == []
        assert _marker_rows(tool_env) == []

    def test_t3_an_unmapped_family_is_refused_and_nothing_is_written(
        self, tool_env, monkeypatch
    ) -> None:
        """T3 — a family the route table does NOT map (e.g.
        "disk-census") is REFUSED with the typed code."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env, with_board=True)
        out = tools[0].invoke(
            {
                "slug": "disk-census-03-x",
                "body": "the body",
                "reason": "the invariant",
            }
        )
        assert out["code"] == "pok_gate_bypass_family_unmapped"
        assert out["family"] == "disk-census"
        assert "admission" not in out
        active = POKRepository(tool_env.engine).list_entries(
            "p1", statuses=("active",)
        )
        assert active == []
        assert _board_items(tool_env) == []
        assert _marker_rows(tool_env) == []

    def test_t4_the_audit_row_records_the_family_taken_from_the_write(
        self, tool_env, monkeypatch
    ) -> None:
        """T4 — the slug's OWN family is recorded (``redundancy``, NOT
        the hard-coded "reason")."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "redundancy-01-x",
                "body": "the body",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "created"
        assert out["family"] == "redundancy"
        rows = _marker_rows(tool_env)
        assert len(rows) == 2
        for row in rows:
            assert "family=redundancy" in (row.judge_explanation or "")
            assert "family=reason" not in (row.judge_explanation or "")

    def test_t5_the_admitted_row_carries_the_route_facts_and_the_envelope_too(
        self, tool_env, monkeypatch
    ) -> None:
        """T5 (the POK case) — the admitted row AND the envelope carry
        unavailable_reason + route + route_fired + store."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "scope-01-x",
                "body": "the body",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "created"
        assert out["admission"] == "heuristic-fallback"
        assert out["unavailable_reason"] == "timeout"
        assert out["family"] == "scope"
        assert out["route"] == "pok"
        assert out["route_fired"] is False
        assert out["store"] == "pok"
        rows = _marker_rows(tool_env)
        assert len(rows) == 2
        for row in rows:
            explanation = row.judge_explanation or ""
            assert "unavailable_reason=timeout" in explanation
            assert "family=scope" in explanation
            assert "route=pok" in explanation
            assert "route_fired=false" in explanation
            assert "store=pok" in explanation
            assert row.confidence is None
            assert row.verdict == "ACCEPT"

    def test_t5_the_routed_row_carries_the_route_facts_and_the_envelope_too(
        self, tool_env, monkeypatch
    ) -> None:
        """T5 (the ROUTED case) — the audit row AND the envelope carry
        the route facts (``route_fired=true`` / the final store)."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        monkeypatch.setattr(pok_tools, "_agent_tool_grants", lambda agent_id: ["board"])
        tools = _tools(tool_env, with_board=True, agent_id="ari")
        out = tools[0].invoke(
            {
                "slug": "durability-01-audited",
                "body": "the release ran at 14:02",
                "reason": "the invariant",
            }
        )
        assert out["route_fired"] is True
        assert out["store"] == "board"
        rows = _marker_rows(tool_env)
        assert len(rows) == 1
        row = rows[0]
        explanation = row.judge_explanation or ""
        assert "unavailable_reason=timeout" in explanation
        assert "family=durability" in explanation
        assert "route=board_or_kv" in explanation
        assert "route_fired=true" in explanation
        assert "store=board" in explanation
        assert row.confidence is None
        assert row.verdict == "ACCEPT"
        assert row.phase == "ADMISSION"
        assert row.candidate_slug == "durability-01-audited"

    def test_the_shadow_posture_never_refuses_and_audits_honestly(
        self, tool_env, monkeypatch
    ) -> None:
        """SHADOW stays ADVISORY — it refuses nothing and routes
        nothing; the audit row says so honestly (route_fired=false /
        store=pok)."""
        _enforce(monkeypatch, on=False)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env, with_board=True)
        out = tools[0].invoke(
            {
                "slug": "durability-01-shadow",
                "body": "the release ran at 14:02",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "created"
        assert out["route_fired"] is False
        assert out["store"] == "pok"
        assert out["family"] == "durability"
        assert out["route"] == "board_or_kv"
        rows = _marker_rows(tool_env)
        assert len(rows) == 2
        for row in rows:
            explanation = row.judge_explanation or ""
            assert "family=durability" in explanation
            assert "route=board_or_kv" in explanation
            assert "route_fired=false" in explanation
            assert "store=pok" in explanation

    def test_the_allow_list_is_derived_from_the_route_table(self) -> None:
        """The allow-list is DERIVED (never hand-typed): it is exactly
        the families whose content class routes back to POK."""
        from daemon.tools.pok import CONTENT_CLASS_ROUTES, REFUSAL_FAMILY_CLASSES

        expected = frozenset(
            family
            for family, content_class in REFUSAL_FAMILY_CLASSES.items()
            if CONTENT_CLASS_ROUTES[content_class]["route"] == "pok"
        )
        assert POK_BYPASS_ADMISSIBLE_FAMILIES == expected
        assert POK_BYPASS_ADMISSIBLE_FAMILIES == {"reason", "redundancy", "scope"}
        # the durability family is NOT admissible — its route fires.
        assert "durability" not in POK_BYPASS_ADMISSIBLE_FAMILIES

    def test_board_kv_grant_does_not_authorize_board_landing(self, tool_env, monkeypatch) -> None:
        """New pin (a) — an agent holding ONLY shared_meta_kv (no board
        grant, not board-authorized) parks the routed fact: 0 board items,
        0 POK rows, a park receipt, store="park", board_authorized False."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        monkeypatch.setattr(pok_tools, "_agent_tool_grants", lambda agent_id: ["shared_meta_kv"])
        tools = _tools(tool_env, with_board=True, agent_id="developer")
        out = tools[0].invoke(
            {
                "slug": "durability-01-kvonly",
                "body": "the release ran at 14:02",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "routed"
        assert out["store"] == "park"
        assert out["board_authorized"] is False
        assert out["destination_available"] is False
        assert out["board_item_id"] is None
        assert out["parking_id"].startswith(PARKING_GATE_ID_PREFIX)
        assert _board_items(tool_env) == []
        active = POKRepository(tool_env.engine).list_entries("p1", statuses=("active",))
        assert active == []
        assert len(_parked_rows(tool_env)) == 1

    def test_authorized_agent_lands_on_board(self, tool_env, monkeypatch) -> None:
        """New pin (b) — a board-authorized agent with an explicit board
        grant lands the fact on the board: 1 board item, board_authorized True."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        monkeypatch.setattr(pok_tools, "_agent_tool_grants", lambda agent_id: ["board"])
        tools = _tools(tool_env, with_board=True, agent_id="ari")
        out = tools[0].invoke(
            {
                "slug": "durability-01-auth",
                "body": "the release ran at 14:02",
                "reason": "the invariant",
            }
        )
        assert out["store"] == "board"
        assert out["board_authorized"] is True
        assert out["destination_available"] is True
        assert len(_board_items(tool_env)) == 1

    def test_board_item_created_by_instance_is_never_agent_id(self, tool_env, monkeypatch) -> None:
        """New pin (c) — created_by_instance is an instance id / system
        token, never the agent id."""
        _enforce(monkeypatch, on=True)
        _install_unavailable_judge(monkeypatch, "timeout")
        monkeypatch.setattr(pok_tools, "_agent_tool_grants", lambda agent_id: ["board"])
        tools = _tools(tool_env, with_board=True, agent_id="ari")
        out = tools[0].invoke(
            {
                "slug": "durability-01-author",
                "body": "the release ran at 14:02",
                "reason": "the invariant",
            }
        )
        assert out["store"] == "board"
        items = _board_items(tool_env)
        assert len(items) == 1
        assert items[0].created_by_instance == "inst-1"
        assert items[0].created_by_instance != "ari"

    def test_shadow_unmapped_family_records_none_route(self, tool_env, monkeypatch) -> None:
        """New pin (d) — F7: SHADOW + an unmapped family records
        route=none / content_class=none (never the operational default)."""
        _enforce(monkeypatch, on=False)
        _install_unavailable_judge(monkeypatch, "timeout")
        tools = _tools(tool_env, with_board=True)
        out = tools[0].invoke(
            {
                "slug": "disk-census-03-x",
                "body": "the body",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "created"
        assert out["family"] == "disk-census"
        assert out["route"] is None
        assert out["content_class"] is None
        assert out["route_fired"] is False
        assert out["store"] == "pok"


# ── the LOSSLESS INTENTIONAL-SUPERSEDE (fold) path ─────────────────────────
#
# The defect this closes (anomaly 90dd8f71): on a SUPERSET fold the
# JUDGE'S rewrite won over the curator's body, and the judge's proposal
# dropped target facts — the curator's new facts AND the target's facts
# could both silently vanish. The marker (``intentional_supersede`` +
# ``carries``) makes the fold deterministic: every declared clause of the
# TARGET row's body must survive into the CANDIDATE body, and the judge's
# rewrite is NEVER persisted on a marker gate.
#
# The judge is a deterministic stub in every leg (no LLM, no network).


#: The TARGET row's body (the fold-from row).
TARGET_BODY = "the deploy gate runs first and the ledger appends the row"

#: A clause of the TARGET body the successor must still contain.
CARRY_CLAUSE = "the ledger appends the row"

#: A clause that is NOT in the TARGET body (a vacuous carry).
FOREIGN_CLAUSE = "the auditor reconciles the census"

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


def _fold_target(
    tool_env, slug: str = "fold-01", body: str = TARGET_BODY, *, pinned: bool = False
):
    """Seed the ACTIVE fold-from row (the TARGET of the fold).

    ``pinned=True`` seeds an UNTOUCHABLE fold-from row so the tier
    pre-check routes the confirmation to the curator (GAP-1).
    """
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
        content_sha256="x",
        created_by_agent="developer",
        source_tier="agent",
        pinned=pinned,
    )
    repo.insert(row)
    return row


def _active_rows(tool_env, project_id: str = "p1"):
    return POKRepository(tool_env.engine).list_entries(
        project_id, statuses=("active",)
    )


def _all_rows(tool_env, project_id: str = "p1"):
    """Every row of the project (active + superseded)."""
    return POKRepository(tool_env.engine).list_entries(
        project_id, statuses=("active", "superseded"), include_superseded_of=True
    )


def _fold_refusal_rows(tool_env, project_id: str = "p1"):
    """The ledger rows that record a fold refusal."""
    return [
        r
        for r in _ledger(tool_env, project_id)
        if "pok_fold_" in (r.judge_explanation or "")
    ]


class TestIntentionalSupersedeFold:
    """The lossless intentional-supersede (fold) path — legs L1..L9."""

    def _marker_judge(self, monkeypatch, *, target_slug="fold-01", merge_kind="delta"):
        """A deterministic MERGE verdict with a LOSSY proposal."""
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-fold",
                target_slug=target_slug,
                merge_kind=merge_kind,
                proposed_body=JUDGE_PROPOSAL,
                proposed_body_sha256="deadbeef",
            ),
        )

    # ── L1 — the lossy fold is REFUSED ────────────────────────────────────

    def test_l1_a_fold_that_drops_a_declared_fact_is_refused(
        self, tool_env, monkeypatch
    ) -> None:
        """L1 — the candidate body MISSING a declared carry clause refuses."""
        _enforce(monkeypatch)
        _fold_target(tool_env)
        tools = _tools(tool_env)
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
        # The MISSING clause is NAMED.
        assert CARRY_CLAUSE in out["error"]
        # NOTHING was written: the ACTIVE row set is unchanged (no new
        # row, no superseded row).
        rows = _active_rows(tool_env)
        assert [r.slug for r in rows] == ["fold-01"]
        assert rows[0].body == TARGET_BODY
        assert [r.slug for r in _all_rows(tool_env)] == ["fold-01"]
        # A ledger row records the refusal.
        refusals = _fold_refusal_rows(tool_env)
        assert len(refusals) == 1
        assert refusals[0].executed is False
        assert "pok_fold_fact_loss" in refusals[0].judge_explanation
        assert refusals[0].phase == "ADMISSION"
        assert refusals[0].verdict == "REJECT"

    # ── L2 — the lossless fold is stored byte-for-byte ───────────────────

    def test_l2_a_lossless_fold_is_stored_byte_for_byte(
        self, tool_env, monkeypatch
    ) -> None:
        """L2 — the curator's body is stored VERBATIM (a supersede)."""
        import hashlib

        _enforce(monkeypatch)
        _fold_target(tool_env)
        self._marker_judge(monkeypatch)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        # The marker gate ASKS (the judge's rewrite never rides the
        # pending) and nothing is written yet.
        assert out["action"] == "confirmation_required"
        assert out["intentional_supersede"] is True
        assert out["carries"] == [CARRY_CLAUSE]
        assert out["proposed_body"] is None
        assert len(_active_rows(tool_env)) == 1
        # The confirming answer executes the fold.
        answer = tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes, confirmed"})
        assert answer["written"] is True
        rows = _active_rows(tool_env)
        # The ACTIVE row COUNT is unchanged (a supersede, not an insert).
        assert len(rows) == 1
        assert rows[0].slug == "fold-01"
        # STORED BYTE-FOR-BYTE.
        assert rows[0].body == CANDIDATE_BODY
        assert rows[0].content_sha256 == hashlib.sha256(
            CANDIDATE_BODY.encode("utf-8")
        ).hexdigest()

    # ── L3 — the judge's rewrite is persisted ONLY when selected ─────────

    def test_l3_a_marker_gate_never_stores_the_judge_rewrite(
        self, tool_env, monkeypatch
    ) -> None:
        """L3 — marker + CONFIRM (no body_choice) stores the CANDIDATE."""
        _enforce(monkeypatch)
        _fold_target(tool_env)
        self._marker_judge(monkeypatch)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes, confirmed"})
        rows = _active_rows(tool_env)
        assert rows[0].body == CANDIDATE_BODY
        # The judge's distinctive text is ABSENT.
        assert JUDGE_PROPOSAL not in rows[0].body

    def test_l3_b_the_proposed_body_choice_is_refused_on_a_marker_gate(
        self, tool_env, monkeypatch
    ) -> None:
        """L3 — marker + body_choice='proposed' is REFUSED."""
        _enforce(monkeypatch)
        _fold_target(tool_env)
        self._marker_judge(monkeypatch)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        answer = tools[3].invoke(
            {
                "gate_id": out["gate_id"],
                "answer": "yes, confirmed",
                "body_choice": "proposed",
            }
        )
        assert answer["code"] == "pok_fold_body_choice_forbidden"
        # NOTHING was written.
        rows = _active_rows(tool_env)
        assert rows[0].body == TARGET_BODY
        assert len(rows) == 1
        # The pending is STILL ANSWERABLE (it was not consumed).
        again = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert again["written"] is True
        assert _active_rows(tool_env)[0].body == CANDIDATE_BODY

    def test_l3_c_an_ordinary_merge_ask_keeps_the_legacy_judge_proposal(
        self, tool_env, monkeypatch
    ) -> None:
        """L3 — the LEGACY plain-CONFIRM behaviour is PINNED (disclosed)."""
        _enforce(monkeypatch)
        _fold_target(tool_env, slug="legacy-01")
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-legacy",
                target_slug="legacy-01",
                merge_kind="delta",
                proposed_body=JUDGE_PROPOSAL,
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "legacy-02", "body": "the same fact", "reason": "the invariant"}
        )
        assert out["action"] == "confirmation_required"
        # No marker → the payload keeps the judge's proposal.
        assert out["proposed_body"] == JUDGE_PROPOSAL
        assert "intentional_supersede" not in out
        tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes, confirmed"})
        rows = _active_rows(tool_env)
        assert rows[0].slug == "legacy-01"
        # LEGACY: the JUDGE'S proposal is what a plain CONFIRM writes.
        assert rows[0].body == JUDGE_PROPOSAL

    def test_l3_d_the_candidate_body_choice_writes_the_curators_body(
        self, tool_env, monkeypatch
    ) -> None:
        """L3 — body_choice='candidate' stores the CANDIDATE body."""
        _enforce(monkeypatch)
        _fold_target(tool_env, slug="legacy-03")
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-legacy3",
                target_slug="legacy-03",
                merge_kind="delta",
                proposed_body=JUDGE_PROPOSAL,
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "legacy-04", "body": "the same fact", "reason": "the invariant"}
        )
        tools[3].invoke(
            {
                "gate_id": out["gate_id"],
                "answer": "yes, confirmed",
                "body_choice": "candidate",
            }
        )
        rows = _active_rows(tool_env)
        assert rows[0].slug == "legacy-03"
        assert rows[0].body == "the same fact"

    def test_l3_e_an_invalid_body_choice_refuses_without_consuming_the_pending(
        self, tool_env, monkeypatch
    ) -> None:
        """L3 — body_choice='bogus' refuses and leaves the gate answerable."""
        _enforce(monkeypatch)
        _fold_target(tool_env)
        self._marker_judge(monkeypatch)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        bogus = tools[3].invoke(
            {
                "gate_id": out["gate_id"],
                "answer": "yes, confirmed",
                "body_choice": "bogus",
            }
        )
        assert bogus["code"] == "pok_gate_body_choice_invalid"
        # NOTHING was written.
        assert _active_rows(tool_env)[0].body == TARGET_BODY
        # The pending was NOT consumed — the same gate still answers.
        again = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert again["written"] is True

    # ── L4 / L5 / L6 — the guard's typed refusals ────────────────────────

    def test_l4_a_marker_without_carries_is_refused(
        self, tool_env, monkeypatch
    ) -> None:
        """L4 — the marker REQUIRES a non-empty carries list."""
        _enforce(monkeypatch)
        _fold_target(tool_env)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
            }
        )
        assert out["code"] == "pok_fold_carries_required"
        # NOTHING was written.
        rows = _active_rows(tool_env)
        assert [r.slug for r in rows] == ["fold-01"]
        assert rows[0].body == TARGET_BODY

    def test_l5_a_carry_clause_absent_from_the_target_is_refused(
        self, tool_env, monkeypatch
    ) -> None:
        """L5 — a carry must really be a clause of the TARGET row."""
        _enforce(monkeypatch)
        _fold_target(tool_env)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [FOREIGN_CLAUSE],
            }
        )
        assert out["code"] == "pok_fold_carry_not_in_target"
        assert FOREIGN_CLAUSE in out["error"]
        # NOTHING was written.
        rows = _active_rows(tool_env)
        assert [r.slug for r in rows] == ["fold-01"]
        assert rows[0].body == TARGET_BODY

    def test_l6_a_marker_on_a_slug_with_no_active_row_is_refused(
        self, tool_env, monkeypatch
    ) -> None:
        """L6 — there must be an ACTIVE row to fold FROM."""
        _enforce(monkeypatch)
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "no-target-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        assert out["code"] == "pok_fold_no_target"
        # NOTHING was written.
        assert _active_rows(tool_env) == []

    # ── L7 — the marker NEVER takes the no_delta no-write branch ────────

    def test_l7_a_marker_gate_never_takes_the_no_delta_branch(
        self, tool_env, monkeypatch
    ) -> None:
        """L7 — the curator's new facts are written (the second loss mode)."""
        _enforce(monkeypatch)
        _fold_target(tool_env)
        # The judge says no_delta — on a MARKER gate that branch is
        # unreachable: the merge_kind is forced to 'delta'.
        self._marker_judge(monkeypatch, merge_kind="no_delta")
        tools = _tools(tool_env)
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
        assert out["merge_kind"] == "delta"
        tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes, confirmed"})
        rows = _active_rows(tool_env)
        # The curator's NEW facts are stored (not dropped).
        assert rows[0].body == CANDIDATE_BODY
        assert "the promotion waits for the soak" in rows[0].body

    # ── L8 — the ordinary (unmarked) write is byte-unchanged ────────────

    def test_l8_a_plain_upsert_needs_no_carries_and_never_refuses(
        self, tool_env, monkeypatch
    ) -> None:
        """L8 — no marker → no carries required, no refusal."""
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            GateVerdict(verdict="ACCEPT", family="scope", gate_id="g-plain"),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "plain-01", "body": "the plain body", "reason": "the invariant"}
        )
        assert out["action"] == "created"
        assert out["slug"] == "plain-01"
        assert not _fold_refusal_rows(tool_env)

    def test_l8_b_an_ordinary_merge_ask_payload_is_byte_unchanged(
        self, tool_env, monkeypatch
    ) -> None:
        """L8 — the ordinary merge ASK payload carries no marker fields."""
        _enforce(monkeypatch)
        _fold_target(tool_env, slug="plain-02")
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-plain2",
                target_slug="plain-02",
                merge_kind="delta",
                proposed_body="the target row body plus the nuance",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "plain-03", "body": "the same fact", "reason": "the invariant"}
        )
        assert out["action"] == "confirmation_required"
        assert out["target_slug"] == "plain-02"
        assert out["proposed_body"] == "the target row body plus the nuance"
        assert "intentional_supersede" not in out
        assert "carries" not in out
        assert "judge_target_slug" not in out

    # ── L9 — the no_delta stamp stays and is LEDGER-VISIBLE ─────────────

    def test_l9_the_no_delta_stamp_is_named_in_the_admission_ledger_row(
        self, tool_env, monkeypatch
    ) -> None:
        """L9 — the stamp survives AND the ledger row names its basis."""
        _enforce(monkeypatch)
        target = _fold_target(tool_env, slug="stamp-01")
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-stamp",
                target_slug="stamp-01",
                merge_kind="no_delta",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {"slug": "stamp-02", "body": "the same fact", "reason": "the invariant"}
        )
        assert out["action"] == "merged"
        assert out["executed"] is False
        # The stamp STILL happens (the design of record mandates it).
        stamped = POKRepository(tool_env.engine).get(target.id)
        assert (stamped.verify_count or 0) >= 1
        # The ADMISSION ledger row NAMES the stamp and its basis.
        admission = [
            r for r in _ledger(tool_env) if r.phase == "ADMISSION" and r.gate_id == "g-stamp"
        ]
        assert admission
        assert "verify_count" in admission[0].judge_explanation
        assert "gate corroboration" in admission[0].judge_explanation

    # ── GAP-1 — the CURATOR-ROUTED marker path threads the marker ──────
    #
    # Pins the F1 fix: ``_mint_pending`` has four call sites; the
    # curator-routed one used to DROP ``intentional_supersede`` and
    # ``fold_carries``. The protection there came only from the TIER gate
    # (``pok_pinned_requires_curator``) — the lossless guard could never
    # fire because the minted pending carried no marker. Re-dropping the
    # marker at that site turns this leg RED.

    def test_gap1_the_curator_routed_marker_pending_carries_the_marker(
        self, tool_env, monkeypatch
    ) -> None:
        """GAP-1 — a marker fold onto a PINNED row routes to the curator
        AND the minted pending carries the marker + carries."""
        _enforce(monkeypatch)
        # The fold-from row is PINNED, so the tier pre-check (target =
        # the candidate's OWN slug under the marker) refuses it for the
        # non-curator ``developer`` and routes the ASK to the curator.
        _fold_target(tool_env, pinned=True)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-gap1",
                target_slug="fold-01",
                merge_kind="delta",
                proposed_body=JUDGE_PROPOSAL,
                proposed_body_sha256="deadbeef",
            ),
        )
        tools = _tools(tool_env)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        # The ASK still routes to the curator — behaviour unchanged.
        assert out["action"] == "confirmation_required"
        assert out["routed_to"] == "curator"
        assert out["curator_agents"] == ["leader", "project-manager"]
        # NOTHING was written (the pending is process memory only).
        rows = _active_rows(tool_env)
        assert [r.slug for r in rows] == ["fold-01"]
        assert rows[0].body == TARGET_BODY
        # THE ASSERTION THAT PINS F1 — the minted pending's OWN fields.
        pending = pok_tools._PENDING_GATES.get(out["gate_id"])
        assert pending is not None
        assert pending.routed_to_curator is True
        assert pending.intentional_supersede is True
        assert pending.fold_carries == (CARRY_CLAUSE,)

    # ── GAP-2 — the ANSWER-TIME guard RE-RUN (fails closed) ────────────
    #
    # Pins criterion #3: the lossless guard runs at ANSWER time, not only
    # at mint, and it runs OUTSIDE the ``gate_fn=None`` bypass. If the
    # guard were ever moved inside the gate slot, this leg would go RED.

    def test_gap2_the_answer_path_re_runs_the_guard_and_fails_closed(
        self, tool_env, monkeypatch
    ) -> None:
        """GAP-2 — the target row's body changes between mint and answer;
        the answer REFUSES and writes nothing."""
        from sqlmodel import Session

        _enforce(monkeypatch)
        target = _fold_target(tool_env)
        _install_judge(
            monkeypatch,
            GateVerdict(
                verdict="MERGE",
                family="redundancy",
                gate_id="g-gap2",
                target_slug="fold-01",
                merge_kind="delta",
                proposed_body=JUDGE_PROPOSAL,
                proposed_body_sha256="deadbeef",
            ),
        )
        tools = _tools(tool_env)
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
        # The guard PASSED at mint (the carry was a clause of the target).
        # Now MUTATE the target row so the declared carry clause is GONE.
        with Session(tool_env.engine) as session:
            row = session.get(ProjectOperatingKnowledge, target.id)
            assert row is not None
            row.body = LOSSY_BODY  # drops CARRY_CLAUSE
            session.add(row)
            session.commit()
        # The answer re-runs the guard against the CURRENT target body and
        # FAILS CLOSED: the carry is no longer a clause of the target.
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["code"] == "pok_fold_carry_not_in_target"
        # NOTHING was written: the target keeps its (mutated) body and no
        # new/superseded row was inserted.
        rows = _active_rows(tool_env)
        assert [r.slug for r in rows] == ["fold-01"]
        assert rows[0].body == LOSSY_BODY
        assert len(_all_rows(tool_env)) == 1
        # The refusal is LEDGERED (executed=False).
        refusals = _fold_refusal_rows(tool_env)
        assert any(
            "pok_fold_carry_not_in_target" in (r.judge_explanation or "")
            and r.executed is False
            for r in refusals
        )


    def test_c1_grown_target_refused_with_pok_fold_target_changed(self, tool_env, monkeypatch):
        from sqlmodel import Session
        _enforce(monkeypatch)
        target = _fold_target(tool_env)
        self._marker_judge(monkeypatch)
        tools = _tools(tool_env)
        out = tools[0].invoke({
            "slug": "fold-01",
            "body": CANDIDATE_BODY,
            "reason": "the invariant",
            "intentional_supersede": True,
            "carries": [CARRY_CLAUSE],
        })
        assert out["action"] == "confirmation_required"
        with Session(tool_env.engine) as session:
            row = session.get(ProjectOperatingKnowledge, target.id)
            row.body = TARGET_BODY + " and a new fact lands here"
            session.add(row)
            session.commit()
        answer = tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes, confirmed"})
        assert answer["code"] == "pok_fold_target_changed"
        rows = _active_rows(tool_env)
        assert rows[0].body == TARGET_BODY + " and a new fact lands here"
        assert len(_all_rows(tool_env)) == 1
        # The refusal is LEDGERED with its verdict + phase + executed=False
        # (a null verdict is INVISIBLE to the census: pok_librarian skips it).
        refusals = _fold_refusal_rows(tool_env)
        assert len(refusals) == 1
        assert "pok_fold_target_changed" in (refusals[0].judge_explanation or "")
        assert refusals[0].verdict == "REJECT"
        assert refusals[0].phase == "ASK_ANSWERED"
        assert refusals[0].executed is False

    def test_c1b_missing_mint_baseline_fails_closed(self, tool_env, monkeypatch):
        """C1b — a marker gate whose mint-time baseline is missing
        (fold_target_body is None) refuses at answer time and writes
        nothing (fail-closed)."""
        _enforce(monkeypatch)
        _fold_target(tool_env)
        self._marker_judge(monkeypatch)
        tools = _tools(tool_env)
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
        # Simulate a marker pending that lost its mint-time baseline.
        pending = pok_tools._PENDING_GATES.get(out["gate_id"])
        assert pending is not None
        assert pending.intentional_supersede is True
        pending.fold_target_body = None
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["code"] == "pok_fold_baseline_missing"
        # NOTHING was written: the active-row set and the target body
        # are unchanged.
        rows = _active_rows(tool_env)
        assert [r.slug for r in rows] == ["fold-01"]
        assert rows[0].body == TARGET_BODY
        assert len(_all_rows(tool_env)) == 1
        # A refusal ledger row exists.
        refusals = _fold_refusal_rows(tool_env)
        assert len(refusals) == 1
        assert "pok_fold_baseline_missing" in (refusals[0].judge_explanation or "")
        assert refusals[0].verdict == "REJECT"
        assert refusals[0].phase == "ASK_ANSWERED"
        assert refusals[0].executed is False
