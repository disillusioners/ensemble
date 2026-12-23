"""ROUND 2 — the commission's ORIGINAL SCENARIO contract for the POK
write-gate LOSSLESS INTENTIONAL-SUPERSEDE (fold) path (anomaly 90dd8f71).

TESTER-OWNED module (round 2). It deliberately does NOT import the
developer's pack (``tests/unit/tools/test_pok_gate_tool_unit.py``) nor
round 1's module (``tests/unit/tools/test_pok_fold_lossless_tester.py``)
— every fixture here is local, so a failure is attributable to THIS
module's legs alone.

WHAT THIS MODULE PINS (the commission's proof contract, end-to-end, in
ONE module):

  (RED)    a lossy fold is REFUSED with a typed code and NOTHING is
           written;
  (GREEN)  a lossless fold is stored BYTE-FOR-BYTE;
  (NEVER)  the judge's ``proposed_body`` is never persisted unless
           ``body_choice`` explicitly selects it.

The three groups are the three scenario legs; each group carries
sub-cases with their own deterministic node ids (see the leg names).

───────────────────────────────────────────────────────────────────────────
DISCLOSED SEMANTICS — the ``carries`` contract (read this before
adjudicating OS-RED):

``carries`` declares the clauses of the TARGET row's body that the
successor must STILL CONTAIN — it does NOT declare the facts the
candidate ADDS. The guard is therefore LOSS-ONLY:

  * ``check_fold_lossless`` (daemon/services/pok_service.py:239-268)
    raises ``pok_fold_carry_not_in_target`` when a declared carry is
    not a clause of the TARGET row (:255) and ``pok_fold_fact_loss``
    when a declared carry did not survive into the CANDIDATE (:264);
  * a candidate that GAINS an undeclared fact is NOT refused — the
    guard has no "the candidate may only add what carries declares"
    clause.

OS-RED-c pins BOTH halves of that fact (the gain is allowed; declaring
an ADDED fact as a carry is refused with ``pok_fold_carry_not_in_target``).
It is the CONTROL the commission needs so a future silent tightening of
the carries semantics becomes visible.

DISCLOSED BYTE-DEVIATION — the leading/trailing-whitespace strip:
the service strips the body BEFORE it is stored
(daemon/services/pok_service.py:652, ``body = body.strip()``), and the
stored digest is ``content_hash(body)`` over the VERBATIM stored string
(:218-220, applied at :1251 on the supersede leg). So for a submitted
body WITHOUT leading/trailing whitespace the contract holds exactly
(``stored == submitted`` AND ``content_sha256 == sha256(submitted)``);
for a body WITH trailing whitespace the stored string is the stripped
one and the digest is ``sha256(stored)`` — NOT ``sha256(submitted)``.
OS-GREEN-a pins the exact contract; OS-GREEN-b pins the deviation with
the exact bytes.

No LLM, no network, no live store: the judge is a deterministic stub,
the engine is a scratch in-memory SQLite (``sqlite://`` + StaticPool).

IMPORT PROOF: the session fixture prints
``[IMPORT-PROOF] daemon=<realpath>`` and asserts that the imported
``daemon`` package resolves INSIDE the worktree root derived from THIS
file's location (realpath, ``os.sep``-anchored so a sibling checkout
cannot satisfy it) — fail loud with ``AssertionError``. It ALSO pins
the TIP SYMBOLS of the change (``intentional_supersede`` /
``expected_target_body`` on ``POKService.upsert`` and ``fold_target_body``
on ``AskUpsertOutcome``) so a stale tree cannot fake a GREEN.
"""

from __future__ import annotations

import hashlib
import inspect
import os
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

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
from daemon.services.pok_service import AskUpsertOutcome, POKService, normalize_body
from daemon.tools import pok as pok_tools
from daemon.tools.pok import create_pok_tools

# ── the import proof ──────────────────────────────────────────────────────

#: THIS file lives at <repo>/tests/unit/tools/test_pok_fold_original_scenario_tester.py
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


def _assert_tip_symbols() -> None:
    """Fail LOUD when the TIP SYMBOLS of the change are missing.

    A stale tree that happens to import cleanly would otherwise fake a
    GREEN: the fold guard's parameters and the mint-time baseline field
    ARE the change.
    """
    params = inspect.signature(POKService.upsert).parameters
    for name in ("intentional_supersede", "carries", "expected_target_body"):
        if name not in params:
            raise AssertionError(
                "[TIP-SYMBOL] FAIL: POKService.upsert has no "
                f"{name!r} parameter (signature: "
                f"{sorted(params)}) — this tree predates the fold change"
            )
    if "fold_target_body" not in AskUpsertOutcome.__dataclass_fields__:
        raise AssertionError(
            "[TIP-SYMBOL] FAIL: AskUpsertOutcome has no "
            "'fold_target_body' field (fields: "
            f"{sorted(AskUpsertOutcome.__dataclass_fields__)}) — this "
            "tree predates the fold change"
        )


@pytest.fixture(scope="session", autouse=True)
def _import_proof_session():
    """Session-scoped proof: print the line so it lands in the pack
    output, and assert the resolution is THIS worktree + the tip
    symbols are present."""
    _assert_daemon_inside_repo()
    _assert_tip_symbols()
    print(
        f"[IMPORT-PROOF] daemon={os.path.realpath(daemon.__file__)}",
        flush=True,
    )
    print(
        "[TIP-SYMBOL] intentional_supersede+expected_target_body on "
        "POKService.upsert; fold_target_body on AskUpsertOutcome",
        flush=True,
    )
    yield


# ── the scenario bodies ───────────────────────────────────────────────────

#: The TARGET row's body (the fold-from row).
TARGET_BODY = "the deploy gate runs first and the ledger appends the row"

#: A clause of the TARGET body the successor must still contain.
CARRY_CLAUSE = "the ledger appends the row"

#: The fact the CANDIDATE ADDS relative to the target (the gain).
EXTRA_FACT = "the promotion waits for the soak"

#: The LOSSLESS candidate — the TARGET's facts PLUS the new one.
CANDIDATE_BODY = f"{TARGET_BODY} and {EXTRA_FACT}"

#: The LOSSY candidate — the declared carry clause is DROPPED.
LOSSY_BODY = f"the deploy gate runs first and {EXTRA_FACT}"

#: The NON-NORMALIZED candidate (round-3 hardening of os_green_a): mixed
#: case + an INTERNAL DOUBLE SPACE, no leading/trailing whitespace.
#:
#: WHY: the lowercase/single-spaced ``CANDIDATE_BODY`` above is ALREADY
#: its own normalization (``normalize_body(body) == body`` and
#: ``body.lower() == body``), so a normalizing mutant
#: (``body = body.lower()`` at daemon/services/pok_service.py:652, or
#: ``content_hash(normalize_body(body))`` at :1251) is a NO-OP on it and
#: the byte-for-byte + hash asserts never exercise the contract. This
#: body is provably NOT equal to its own normalization, so those mutants
#: necessarily break the asserts.
#:
#: The carry clause and the extra fact stay LITERAL substrings (the
#: capitalisation is only on the first word), so the leg's existing
#: containment asserts keep their meaning.
NON_NORMALIZED_CANDIDATE_BODY = (
    "The deploy gate runs first  and the ledger appends the row and the "
    "promotion waits for the soak"
)

#: The judge's distinctive proposal text — it must NEVER be stored on a
#: marker gate (its presence in a stored body is the failure signal).
JUDGE_PROPOSAL = "JUDGE REWRITE: drop the ledger clause and invert the outcome"

#: A distinctive token INSIDE the judge's proposal (the absence
#: assertion uses the whole string; the token keeps it non-vacuous even
#: if the proposal is ever re-worded around the sentence).
JUDGE_PROPOSAL_TOKEN = "invert the outcome"


def _sha256(text: str) -> str:
    """sha256 over the VERBATIM string's UTF-8 bytes — the service's
    ``content_hash`` convention (daemon/services/pok_service.py:218-220)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── the fixture bodies ────────────────────────────────────────────────────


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
    """Seed the ACTIVE fold-from row (the TARGET of the fold).

    ``content_sha256="x"`` is a SENTINEL: the seeded row's digest is
    deliberately wrong, so a leg that asserts "the ancestor's digest is
    untouched" is not vacuous.
    """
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
    """The real POK tool set over the scratch store (a fake manager).

    Index 0 is ``pok_upsert`` and index 3 is ``pok_gate_answer``.
    """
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


def _install_judge(
    monkeypatch,
    gate_id: str = "g-original",
    target_slug: str = "fold-01",
    merge_kind: str = "delta",
):
    """A deterministic MERGE verdict carrying the judge's rewrite.

    No LLM: the judge is a stub. The proposal is the distinctive text
    the NEVER legs hunt for in the stored body.

    The verdict's ``gate_id`` is UNIQUE PER CALL (``<gate_id>#<n>``):
    the EXECUTION ledger row is keyed ``(project_id, gate_id, phase)``
    and the ledger carries a DB-level chain-idempotency index
    (``uq_pok_ledger_gate_chain``,
    daemon/repositories/pok/models.py:533-541) — so a REUSED gate id
    would abort the SECOND fold's write transaction. (That abort is a
    KNOWN PRODUCT DEFECT — the ledger-chain collision is mis-reported
    as ``pok_slug_conflict``; see the report. The module does not
    depend on it: every mint gets its own chain key.)"""
    counter = {"n": 0}

    def _fake(**kwargs):
        counter["n"] += 1
        return GateVerdict(
            verdict="MERGE",
            family="redundancy",
            gate_id=f"{gate_id}#{counter['n']}",
            target_slug=target_slug,
            merge_kind=merge_kind,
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


def _assert_store_untouched(store, target: ProjectOperatingKnowledge) -> None:
    """NOTHING WAS WRITTEN: exactly one row (the seeded target's id),
    the body's untouched, the SENTINEL digest untouched, no superseded
    generation, and no new POK row."""
    rows = _active_rows(store)
    assert [r.slug for r in rows] == ["fold-01"]
    assert rows[0].id == target.id
    assert rows[0].body == TARGET_BODY
    assert rows[0].content_sha256 == "x"
    assert rows[0].status == "active"
    assert len(_all_rows(store)) == 1
    assert len(_fold_refusal_rows(store)) <= 1


def _mint_fold(tools, body: str = CANDIDATE_BODY, carries=None, slug: str = "fold-01"):
    """The marker write: an intentional supersede with an explicit
    carries list. Returns the tool payload."""
    return tools[0].invoke(
        {
            "slug": slug,
            "body": body,
            "reason": "the invariant",
            "intentional_supersede": True,
            "carries": [CARRY_CLAUSE] if carries is None else carries,
        }
    )


# ═══════════════════════════════════════════════════════════════════════════
# the legs
# ═══════════════════════════════════════════════════════════════════════════


class TestOriginalScenarioContract:
    """The commission's ORIGINAL SCENARIO contract (RED / GREEN / NEVER)."""

    # ── OS-RED ────────────────────────────────────────────────────────────

    def test_os_red_a_lossy_fold_is_refused_with_pok_fold_fact_loss(
        self, store, monkeypatch
    ) -> None:
        """OS-RED-a — a LOSSY fold (the candidate DROPS a declared
        carry clause) is REFUSED with the typed code the branch raises
        for this shape — ``pok_fold_fact_loss``
        (daemon/services/pok_service.py:264, raised by
        ``check_fold_lossless`` at :719) — and NOTHING is written.

        The code is DERIVED, not guessed: ``check_fold_lossless``
        (:239-268) runs two checks in order — a carry that is not a
        clause of the TARGET raises ``pok_fold_carry_not_in_target``
        (:255); a carry that did not survive into the CANDIDATE raises
        ``pok_fold_fact_loss`` (:264). This leg's candidate keeps the
        carry OUT of the candidate while the carry IS a clause of the
        target, so the FIRST check passes and the SECOND one fires:
        ``pok_fold_fact_loss``.
        """
        _assert_daemon_inside_repo()
        _assert_tip_symbols()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-red-a")
        tools = _tools(store)
        out = _mint_fold(tools, body=LOSSY_BODY)
        # The typed refusal, surfaced verbatim by the tool.
        assert out["code"] == "pok_fold_fact_loss"
        # A refusal carries NO "action" key — nothing was written.
        assert "action" not in out
        # The MISSING clause is NAMED in the refusal message.
        assert CARRY_CLAUSE in out["error"]
        # NOTHING was written: no new row, no superseded generation,
        # the target's body and its SENTINEL digest are untouched.
        _assert_store_untouched(store, target)
        # The gain never reached the store either.
        assert EXTRA_FACT not in _active_rows(store)[0].body

    def test_os_red_b_the_refusal_is_ledgered_as_reject_and_not_executed(
        self, store, monkeypatch
    ) -> None:
        """OS-RED-b — the refusal is LEDGERED fail-closed: exactly one
        fold-refusal row, ``verdict="REJECT"`` (never None — the
        librarian tallies ``elif row.verdict:``), ``executed=False`` and
        ``phase="ADMISSION"`` (the mint-time refusal,
        daemon/tools/pok.py:2511-2514)."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-red-b")
        tools = _tools(store)
        out = _mint_fold(tools, body=LOSSY_BODY)
        assert out["code"] == "pok_fold_fact_loss"
        refusals = _fold_refusal_rows(store)
        assert len(refusals) == 1
        row = refusals[0]
        assert row.verdict == "REJECT"
        assert row.executed is False
        assert row.phase == "ADMISSION"
        assert "pok_fold_fact_loss" in (row.judge_explanation or "")
        # NOTHING was written.
        _assert_store_untouched(store, target)

    def test_os_red_c_the_carries_contract_declares_target_clauses(
        self, store, monkeypatch
    ) -> None:
        """OS-RED-c — the CONTROL + the carries-semantics pin.

        (i)  The SUPERSET candidate (the target's body PLUS a fact that
             is NOT declared in ``carries``) is NOT refused by the carry
             guard: the guard is LOSS-ONLY
             (``check_fold_lossless`` :239-268 checks that a declared
             carry survives INTO the candidate — it has no clause
             policing facts the candidate ADDS). The write proceeds to
             the ASK and NOTHING is written yet.

        (ii) The SAME superset with the ADDED fact DECLARED in
             ``carries`` IS refused — with ``pok_fold_carry_not_in_target``
             (:255), because a carry must really be a clause of the
             TARGET row (otherwise it would attest nothing).

        This leg pins the contract's actual semantics so a silent
        tightening (or loosening) of the carries contract becomes
        visible, and it pins the CONTROL the commission needs: the
        superset shape OS-GREEN stores is the one the carry guard does
        NOT refuse.
        """
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-red-c")
        tools = _tools(store)
        # (i) the undeclared gain is allowed by the guard.
        out = _mint_fold(tools, body=CANDIDATE_BODY, carries=[CARRY_CLAUSE])
        assert "code" not in out
        assert out["action"] == "confirmation_required"
        # NOTHING was written at mint time.
        _assert_store_untouched(store, target)
        # The pending carries the CANDIDATE (not the judge's rewrite).
        pending = pok_tools._PENDING_GATES.get(out["gate_id"])
        assert pending is not None
        assert pending.body == CANDIDATE_BODY
        assert pending.proposed_body is None
        assert pending.fold_carries == (CARRY_CLAUSE,)
        assert pending.intentional_supersede is True
        # (ii) declaring the ADDED fact as a carry refuses.
        out2 = _mint_fold(
            tools, body=CANDIDATE_BODY, carries=[CARRY_CLAUSE, EXTRA_FACT]
        )
        assert out2["code"] == "pok_fold_carry_not_in_target"
        assert EXTRA_FACT in out2["error"]
        # STILL nothing was written.
        _assert_store_untouched(store, target)

    # ── OS-GREEN ──────────────────────────────────────────────────────────

    def test_os_green_a_a_lossless_fold_is_stored_byte_for_byte(
        self, store, monkeypatch
    ) -> None:
        """OS-GREEN-a — a LOSSLESS fold (the candidate keeps every
        declared carry) is accepted and stored BYTE-FOR-BYTE.

        (i)  the STORED body's string == the SUBMITTED body's string,
             character for character (no normalization, no case-fold,
             no whitespace collapse);
        (ii) the STORED row's ``content_sha256`` == ``sha256`` of the
             SUBMITTED body — the field is ``content_sha256`` and the
             convention is sha256 over the VERBATIM stored string
             (``content_hash`` :218-220, applied at :1251).

        The fold is a SUPERSEDE (count-preserving): one row leaves
        ``active``, one enters it — never an extra active row.

        ROUND-3 HARDENING: the submitted body is the NON-NORMALIZED one
        (``NON_NORMALIZED_CANDIDATE_BODY`` — mixed case + an internal
        double space, no leading/trailing whitespace), so
        ``normalize_body(body) != body`` and ``body.lower() != body``:
        the byte-for-byte + hash asserts now actually EXERCISE the
        contract instead of being no-ops against a normalizing mutant
        (``body = body.lower()`` at daemon/services/pok_service.py:652,
        or ``content_hash(normalize_body(body))`` at :1251). The fixture
        proof asserts below are the non-vacuity guarantee.
        """
        _assert_daemon_inside_repo()
        _assert_tip_symbols()
        # The FIXTURE PROOF: the submitted body is provably NOT equal to
        # its own normalization (mixed case + internal double space).
        assert normalize_body(NON_NORMALIZED_CANDIDATE_BODY) != (
            NON_NORMALIZED_CANDIDATE_BODY
        )
        assert NON_NORMALIZED_CANDIDATE_BODY.lower() != NON_NORMALIZED_CANDIDATE_BODY
        assert "  " in NON_NORMALIZED_CANDIDATE_BODY
        assert not NON_NORMALIZED_CANDIDATE_BODY.startswith(" ")
        assert not NON_NORMALIZED_CANDIDATE_BODY.endswith(" ")
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-green-a")
        tools = _tools(store)
        out = _mint_fold(tools, body=NON_NORMALIZED_CANDIDATE_BODY)
        # The marker gate ASKS first: nothing is written at mint time.
        assert out["action"] == "confirmation_required"
        assert "code" not in out
        assert out["intentional_supersede"] is True
        assert out["carries"] == [CARRY_CLAUSE]
        assert out["proposed_body"] is None
        _assert_store_untouched(store, target)
        # The confirming answer executes the fold.
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["written"] is True
        assert "code" not in answer
        assert answer["action"] == "superseded"
        # NO refusal code was returned on either leg of the round trip.
        assert not _fold_refusal_rows(store)
        rows = _active_rows(store)
        assert len(rows) == 1
        successor = rows[0]
        assert successor.slug == "fold-01"
        # (i) BYTE-FOR-BYTE: the stored string IS the submitted string.
        assert successor.body == NON_NORMALIZED_CANDIDATE_BODY
        assert isinstance(successor.body, str)
        assert len(successor.body) == len(NON_NORMALIZED_CANDIDATE_BODY)
        # (ii) the digest IS sha256 of the submitted body.
        assert successor.content_sha256 == _sha256(NON_NORMALIZED_CANDIDATE_BODY)
        # The carried fact and the target's facts are present.
        assert CARRY_CLAUSE in successor.body
        assert EXTRA_FACT in successor.body
        # The judge's rewrite was NEVER stored.
        assert JUDGE_PROPOSAL not in successor.body
        assert JUDGE_PROPOSAL_TOKEN not in successor.body
        # COUNT-PRESERVING: the ancestor is superseded, not duplicated.
        all_rows = _all_rows(store)
        assert len(all_rows) == 2
        ancestor = [r for r in all_rows if r.id == target.id][0]
        assert ancestor.status == "superseded"
        assert ancestor.body == TARGET_BODY
        assert ancestor.content_sha256 == "x"
        assert ancestor.superseded_by_id == successor.id
        assert successor.id != target.id

    def test_os_green_b_the_stored_hash_is_sha256_of_the_exact_stored_string(
        self, store, monkeypatch
    ) -> None:
        """OS-GREEN-b — the storage-integrity + byte-deviation pin.

        The service strips the body BEFORE it is stored
        (daemon/services/pok_service.py:652, ``body = body.strip()``)
        and the digest is ``content_hash(body)`` over the VERBATIM
        stored string (:218-220). So:

        * ``stored.content_sha256 == sha256(stored.body)`` — the
          storage-integrity invariant (stored == hash(stored));
        * for a submitted body WITHOUT leading/trailing whitespace the
          contract holds exactly (``stored == submitted`` AND
          ``content_sha256 == sha256(submitted)``) — proven by the
          canonical shape here;
        * for a submitted body WITH trailing whitespace the stored
          string is the STRIPPED one, so ``content_sha256 ==
          sha256(submitted)`` CANNOT hold — the DEVIATION is pinned
          with the exact bytes here (this is a FINDING, not a
          papering-over: the strip is a pre-existing, disclosed
          behaviour of the write path, not a fold-specific
          normalization).
        """
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-green-b")
        tools = _tools(store)
        # The CANONICAL shape: no leading/trailing whitespace → the
        # contract holds exactly.
        out = _mint_fold(tools, body=CANDIDATE_BODY)
        assert out["action"] == "confirmation_required"
        tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes, confirmed"})
        successor = _active_rows(store)[0]
        assert successor.body == CANDIDATE_BODY
        assert successor.content_sha256 == _sha256(CANDIDATE_BODY)
        # The DEVIATION shape: trailing whitespace → the stored string
        # is stripped, the digest follows the STORED string.
        seeded2 = _seed_target(store, slug="fold-02")
        out2 = _mint_fold(tools, body=CANDIDATE_BODY + "   ", slug="fold-02")
        assert out2["action"] == "confirmation_required"
        tools[3].invoke({"gate_id": out2["gate_id"], "answer": "yes, confirmed"})
        stripped = [
            r
            for r in _active_rows(store)
            if r.slug == "fold-02"
        ][0]
        submitted = CANDIDATE_BODY + "   "
        # The EXACT bytes involved.
        assert submitted.endswith("   ")
        assert not stripped.body.endswith("   ")
        # The stored string is the stripped one.
        assert stripped.body == submitted.strip()
        assert stripped.body == CANDIDATE_BODY
        # Storage integrity: the digest is sha256 of the EXACT stored
        # string.
        assert stripped.content_sha256 == _sha256(stripped.body)
        # The contract deviation, pinned: sha256(submitted) != the
        # stored digest, because the service stripped first.
        assert stripped.content_sha256 != _sha256(submitted)
        assert _sha256(submitted) != _sha256(stripped.body)
        # The row set is exactly the two folds' ancestors + successors.
        assert len(_all_rows(store)) == 4
        assert seeded2.id in [r.id for r in _all_rows(store)]

    def test_os_green_c_only_the_body_and_its_hash_change_on_the_fold(
        self, store, monkeypatch
    ) -> None:
        """OS-GREEN-c — NOTHING ELSE CHANGED: the fold mutates the body
        and its digest and flips the lineage, and leaves every other
        field of the successor and of the ancestor untouched."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-green-c")
        tools = _tools(store)
        out = _mint_fold(tools, body=CANDIDATE_BODY)
        tools[3].invoke({"gate_id": out["gate_id"], "answer": "yes, confirmed"})
        successor = _active_rows(store)[0]
        ancestor = [
            r for r in _all_rows(store) if r.id == target.id
        ][0]
        # The successor carries the submitted identity + the inherited
        # tier — the fold changed the BODY, not the metadata.
        assert successor.slug == target.slug
        assert successor.domain == target.domain
        assert successor.provenance == target.provenance
        assert successor.audience == target.audience
        assert successor.source_tier == target.source_tier
        assert successor.pinned is False
        assert successor.disputed is False
        assert successor.status == "active"
        assert successor.created_by_agent == "developer"
        # The ONLY changed fields on the successor: body + digest.
        assert successor.body != ancestor.body
        assert successor.content_sha256 != ancestor.content_sha256
        assert successor.content_sha256 == _sha256(successor.body)
        # The ancestor's CONTENT is untouched (only its status and the
        # lineage pointer moved).
        assert ancestor.body == TARGET_BODY
        assert ancestor.content_sha256 == "x"
        assert ancestor.slug == "fold-01"
        assert ancestor.domain == target.domain
        assert ancestor.source_tier == target.source_tier
        assert ancestor.status == "superseded"
        assert ancestor.superseded_by_id == successor.id
        # No extra row: exactly the ancestor + the successor.
        assert len(_all_rows(store)) == 2
        assert len(_active_rows(store)) == 1

    # ── OS-NEVER ──────────────────────────────────────────────────────────

    def test_os_never_a_the_candidate_path_never_persists_the_proposal(
        self, store, monkeypatch
    ) -> None:
        """OS-NEVER-a — the CANDIDATE path (a plain CONFIRM with NO
        ``body_choice``) on a marker gate NEVER persists the judge's
        ``proposed_body``: the stored body IS the curator's submitted
        body, character for character, and the judge's distinctive text
        is ABSENT.

        The proposal never even reaches the pending
        (``proposal = None`` on a marker pending —
        daemon/tools/pok.py:2105; the ASK payload's ``proposed_body`` is
        ``None`` too, :2300)."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-never-a")
        tools = _tools(store)
        out = _mint_fold(tools, body=CANDIDATE_BODY)
        assert out["action"] == "confirmation_required"
        # The proposal never rides the marker pending.
        assert out["proposed_body"] is None
        pending = pok_tools._PENDING_GATES.get(out["gate_id"])
        assert pending is not None
        assert pending.proposed_body is None
        assert pending.intentional_supersede is True
        # The confirming answer (NO body_choice) writes the CANDIDATE.
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["written"] is True
        assert "code" not in answer
        stored = _active_rows(store)[0]
        assert stored.body == CANDIDATE_BODY
        assert JUDGE_PROPOSAL not in stored.body
        assert JUDGE_PROPOSAL_TOKEN not in stored.body
        # Nothing else changed.
        assert len(_all_rows(store)) == 2
        assert len(_active_rows(store)) == 1
        assert [r for r in _all_rows(store) if r.id == target.id][0].body == TARGET_BODY

    def test_os_never_b_body_choice_candidate_persists_the_candidate_body(
        self, store, monkeypatch
    ) -> None:
        """OS-NEVER-b — the EXPLICIT ``body_choice="candidate"`` selection
        persists the curator's body, NOT the judge's proposal
        (daemon/tools/pok.py:3094-3095).

        ROUND-3 HARDENING: the PENDING STATE is asserted at answer time
        (``pending.proposed_body is None`` and
        ``pending.intentional_supersede is True``) — the stored-body
        equality alone CANNOT catch the single-site mutant that sets the
        marker pending's ``proposed_body`` to the candidate body
        (``proposal = None`` → ``proposal = candidate_body`` at
        daemon/tools/pok.py:2144): that mutant leaves the stored body
        unchanged, so only the state assertion REDs."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-never-b")
        tools = _tools(store)
        out = _mint_fold(tools, body=CANDIDATE_BODY)
        assert out["action"] == "confirmation_required"
        # The PENDING STATE at answer time: a marker pending carries NO
        # proposal (the judge's rewrite never rides a marker pending).
        pending = pok_tools._PENDING_GATES.get(out["gate_id"])
        assert pending is not None
        assert pending.proposed_body is None
        assert pending.intentional_supersede is True
        answer = tools[3].invoke(
            {
                "gate_id": out["gate_id"],
                "answer": "yes, confirmed",
                "body_choice": "candidate",
            }
        )
        assert answer["written"] is True
        assert "code" not in answer
        stored = _active_rows(store)[0]
        assert stored.body == CANDIDATE_BODY
        assert JUDGE_PROPOSAL not in stored.body
        assert JUDGE_PROPOSAL_TOKEN not in stored.body
        assert len(_all_rows(store)) == 2
        assert len(_active_rows(store)) == 1
        assert [r for r in _all_rows(store) if r.id == target.id][0].body == TARGET_BODY

    def test_os_never_c_body_choice_proposed_is_refused_on_a_marker_gate(
        self, store, monkeypatch
    ) -> None:
        """OS-NEVER-c — on a MARKER gate the judge's proposal cannot be
        selected AT ALL: ``body_choice="proposed"`` is REFUSED with
        ``pok_fold_body_choice_forbidden`` (daemon/tools/pok.py:2968-2993),
        NOTHING is written, and the gate stays ANSWERABLE (the refusal
        runs BEFORE the pending is consumed) — a later
        ``body_choice="candidate"`` answer still writes the curator's
        body.

        So on the fold path the commission's NEVER claim holds in its
        STRICTEST form: the proposal is never persisted, not even by an
        explicit selection."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-never-c")
        tools = _tools(store)
        out = _mint_fold(tools, body=CANDIDATE_BODY)
        assert out["action"] == "confirmation_required"
        answer = tools[3].invoke(
            {
                "gate_id": out["gate_id"],
                "answer": "yes, confirmed",
                "body_choice": "proposed",
            }
        )
        # The typed refusal.
        assert answer["code"] == "pok_fold_body_choice_forbidden"
        assert answer.get("written") is not True
        # NOTHING was written.
        _assert_store_untouched(store, target)
        # The refusal is LEDGERED (ASK_ANSWERED, not executed).
        refusals = [
            r
            for r in _ledger(store)
            if "pok_fold_body_choice_forbidden" in (r.judge_explanation or "")
        ]
        assert len(refusals) == 1
        assert refusals[0].phase == "ASK_ANSWERED"
        assert refusals[0].executed is False
        # The gate is STILL ANSWERABLE — the refusal did not launder
        # anything and did not spend the pending.
        pending = pok_tools._PENDING_GATES.get(out["gate_id"])
        assert pending is not None
        answer2 = tools[3].invoke(
            {
                "gate_id": out["gate_id"],
                "answer": "yes, confirmed",
                "body_choice": "candidate",
            }
        )
        assert answer2["written"] is True
        stored = _active_rows(store)[0]
        assert stored.body == CANDIDATE_BODY
        assert JUDGE_PROPOSAL not in stored.body
        assert JUDGE_PROPOSAL_TOKEN not in stored.body
        assert len(_active_rows(store)) == 1

    def test_os_never_d_the_proposed_body_is_reachable_only_by_an_explicit_choice(
        self, store, monkeypatch
    ) -> None:
        """OS-NEVER-d — the EXPLICIT-SELECTION half: the exception EXISTS
        and is reachable through an explicit ``body_choice`` argument.

        On an ORDINARY (unmarked) merge ASK the judge's ``proposed_body``
        IS the persisted body when ``body_choice="proposed"`` is passed
        (daemon/tools/pok.py:3096-3097) — the exception is real and
        reachable, and ``body_choice="candidate"`` on the same shape
        persists the candidate instead.

        API-SURFACE pin: ``pok_gate_answer`` exposes ``body_choice``
        and its DEFAULT is ``None`` — it is NEVER defaulted to
        ``"proposed"``, so the proposal can only be persisted by an
        EXPLICIT argument (on the fold path: never at all)."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        _seed_target(store, slug="merge-01")
        _install_judge(monkeypatch, gate_id="g-never-d", target_slug="merge-01")
        tools = _tools(store)
        # The API SURFACE: the parameter exists, and its default is
        # never "proposed".
        schema = tools[3].args_schema
        assert "body_choice" in schema.model_fields
        assert schema.model_fields["body_choice"].default is None
        # An ordinary merge ASK: the proposal IS available.
        out = tools[0].invoke(
            {
                "slug": "merge-01",
                "body": "the candidate body for the ordinary merge",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "confirmation_required"
        assert out["proposed_body"] == JUDGE_PROPOSAL
        answer = tools[3].invoke(
            {
                "gate_id": out["gate_id"],
                "answer": "yes, confirmed",
                "body_choice": "proposed",
            }
        )
        assert answer["written"] is True
        stored = [r for r in _active_rows(store) if r.slug == "merge-01"][0]
        # The EXPLICIT selection persisted the JUDGE'S PROPOSAL.
        assert stored.body == JUDGE_PROPOSAL
        assert JUDGE_PROPOSAL_TOKEN in stored.body
        # Nothing else changed: ONE active row (a supersede, not an
        # extra row) and the ancestor is untouched.
        assert [r.slug for r in _active_rows(store)] == ["merge-01"]
        assert len(_all_rows(store)) == 2
        ancestor = [r for r in _all_rows(store) if r.slug == "merge-01" and r.status == "superseded"]
        assert len(ancestor) == 1
        assert ancestor[0].body == TARGET_BODY

    def test_os_never_e_the_ordinary_merge_ask_legacy_default_is_disclosed(
        self, store, monkeypatch
    ) -> None:
        """OS-NEVER-e — the DISCLOSED legacy default, pinned so the
        commission's NEVER claim is stated PRECISELY.

        On an ORDINARY (unmarked) merge ASK a plain CONFIRM with NO
        ``body_choice`` ALSO persists the judge's proposal
        (``proposed_body or body`` — daemon/tools/pok.py:3098). The
        tool prose discloses this ("a plain CONFIRM on an ordinary
        merge ASK still persists the JUDGE'S PROPOSAL"), but it means
        the commission's NEVER claim ("the judge's proposed_body is
        never persisted unless body_choice explicitly selects it")
        holds on the FOLD path ONLY. This leg pins the legacy
        behaviour so the boundary is visible, and pins that the
        ``body_choice="candidate"`` selection does NOT take it."""
        _assert_daemon_inside_repo()
        _enforce(monkeypatch)
        _seed_target(store, slug="merge-02")
        _install_judge(monkeypatch, gate_id="g-never-e", target_slug="merge-02")
        tools = _tools(store)
        # The explicit "candidate" selection takes the candidate body.
        out = tools[0].invoke(
            {
                "slug": "merge-02",
                "body": "the candidate body for the ordinary merge",
                "reason": "the invariant",
            }
        )
        assert out["action"] == "confirmation_required"
        answer = tools[3].invoke(
            {
                "gate_id": out["gate_id"],
                "answer": "yes, confirmed",
                "body_choice": "candidate",
            }
        )
        assert answer["written"] is True
        stored = [r for r in _active_rows(store) if r.slug == "merge-02"][0]
        assert stored.body == "the candidate body for the ordinary merge"
        assert JUDGE_PROPOSAL not in stored.body
        assert JUDGE_PROPOSAL_TOKEN not in stored.body
        # And the LEGACY default (no body_choice) takes the proposal.
        _seed_target(store, slug="merge-03")
        _install_judge(monkeypatch, gate_id="g-never-e-2", target_slug="merge-03")
        out2 = tools[0].invoke(
            {
                "slug": "merge-03",
                "body": "the candidate body for the ordinary merge",
                "reason": "the invariant",
            }
        )
        assert out2["action"] == "confirmation_required"
        answer2 = tools[3].invoke(
            {"gate_id": out2["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer2["written"] is True
        stored2 = [r for r in _active_rows(store) if r.slug == "merge-03"][0]
        assert stored2.body == JUDGE_PROPOSAL
        # Nothing else changed: exactly the two merges' ancestors +
        # successors, two active rows.
        assert sorted(r.slug for r in _active_rows(store)) == ["merge-02", "merge-03"]
        assert len(_all_rows(store)) == 4
