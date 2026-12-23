"""ROUND 3 — the DISCRIMINATING byte-for-byte (OS-GREEN) fold legs.

TESTER-OWNED module (round 3). It deliberately does NOT import
round 1's module (``tests/unit/tools/test_pok_fold_lossless_tester.py``)
nor round 2's (``tests/unit/tools/test_pok_fold_original_scenario_tester.py``)
— every fixture here is local, so a failure is attributable to THIS
module's legs alone.

WHY THIS MODULE EXISTS (measured by the independent mutation worker, not
inferred):

  1. Round 2's OS-GREEN fixtures were ALREADY lowercase + single-spaced,
     so ``normalize_body(body) == body`` and ``body.lower() == body`` —
     the mutants ``content_sha256=content_hash(normalize_body(body))``
     (pok_service.py:1251) and ``body = body.lower()`` (pok_service.py:652)
     were NO-OPS → round 2's G-a stayed GREEN under both. The hash site
     and the case-folding site were NOT pinned by those fixtures.

  2. The service strip at pok_service.py:652 is MASKED end-to-end: the
     TOOL layer already strips the submitted body at daemon/tools/pok.py:1914
     (``body=body.strip()``) when minting the pending, and the answer path
     then takes ``body = pending.body`` — so the service never sees the
     trailing whitespace. Consequence: the deviation round 2's G-b pins is
     produced by the TOOL-layer strip, NOT by the service strip (round 2's
     D3 root-cause attribution was wrong). The leg pins the OBSERVABLE
     behaviour; this docstring carries the attribution.

  3. Round 2's N-b recipe aimed at the wrong branch: ``body_choice="candidate"``
     is handled at pok.py:3094-3095, BEFORE the :3098 branch it mutated, so
     the :3098 branch is unreachable for N-b's shape. (N-b the LEG is fine;
     only its mutant selection was wrong — the corrected recipe is quoted in
     the report, not re-leg'd here.)

  4. Round 2's R-a pins the refusal CODE (proved RED by the code mutant) but
     not the message prose: removing the ``" — missing "`` fragment keeps
     the clause in the next line of the same message
     (``from the candidate body: {missing!r}``), so the substring survives.
     That is acceptable — not chased here.

WHAT THIS MODULE PINS (the DISCRIMINATING OS-GREEN contract):

  BB-A — the fold is stored byte-for-byte on a NON-normalized body (mixed
         case + an internal double space, NO leading/trailing whitespace).
         The fixture is provably non-normalized
         (``normalize_body(submitted) != submitted``), so any normalizing
         mutant (``.lower()``, ``split()``, ``normalize_body``) necessarily
         breaks (i) and (ii), and the explicit containment asserts that the
         mixed case and the internal double space SURVIVE (so a ``.lower()``
         mutant REDs on its own, and a ``split()`` mutant REDs on its own).

  BB-B — the DISCLOSED deviation, with the CORRECT root cause: submit a body
         with TRAILING whitespace. The observable contract:
           * ``stored.body == submitted.strip()``
           * ``stored.content_sha256 == sha256(stored.body)`` (integrity)
           * ``stored.content_sha256 != sha256(submitted)`` (the deviation)
           * the stored body carries NO trailing whitespace.
         Attribution: the strip is applied by the TOOL layer at
         daemon/tools/pok.py:1914 (``body=body.strip()``) when minting the
         pending; the service strip at daemon/services/pok_service.py:652 is
         REDUNDANT on this path (it only ever sees an already-stripped body).
         The leg pins the OBSERVABLE behaviour; this docstring carries the
         attribution. (BB-C is the CONTROL that stays GREEN under the
         tool-strip mutant while BB-B is claimed to RED under it — see the
         recipe note in the report; in practice the service strip at :652
         compensates, so the tool-layer mutant alone is a NO-OP for BB-B's
         deviation asserts — both strips must be mutated to RED them. This is
         reported as a recipe/claim discrepancy, not a product defect.)

  BB-C — the canonical no-whitespace case stays exact: a body with NO
         leading/trailing whitespace but WITH mixed case + internal double
         space; assert ``stored.body == submitted``,
         ``stored.content_sha256 == sha256(submitted)`` and
         ``sha256(stored.body) == sha256(submitted)`` (the hash covers the
         submitted string exactly when nothing is stripped). BB-C is the
         CONTROL for the tool-strip mutant: it has no trailing whitespace, so
         the tool strip is a no-op and it stays GREEN.

Every leg also asserts nothing else changed (row count, ancestor body/status/
digest untouched, no refusal code unless stated).

No LLM, no network, no live store: the judge is a deterministic stub, the
engine is a scratch in-memory SQLite (``sqlite://`` + StaticPool).

IMPORT PROOF: the session fixture prints
``[IMPORT-PROOF] daemon=<realpath>`` and asserts that the imported ``daemon``
package resolves INSIDE the worktree root derived from THIS file's location
(realpath, ``os.sep``-anchored so a sibling checkout cannot satisfy it) —
fail loud with ``AssertionError``. It ALSO pins the TIP SYMBOLS of the change
(``intentional_supersede`` / ``expected_target_body`` on ``POKService.upsert``
and ``fold_target_body`` on ``AskUpsertOutcome``) so a stale tree cannot fake
a GREEN.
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
from daemon.services.pok_service import POKService, fold_normalize, normalize_body
from daemon.tools import pok as pok_tools
from daemon.tools.pok import create_pok_tools

# ── the import proof ──────────────────────────────────────────────────────

#: THIS file lives at <repo>/tests/unit/tools/test_pok_fold_byte_for_byte_tester.py
#: → the worktree root is exactly three parents up.
_REPO_ROOT = os.path.realpath(
    os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..")
)


def _assert_daemon_inside_repo() -> None:
    resolved = os.path.realpath(daemon.__file__)
    if not resolved.startswith(_REPO_ROOT + os.sep):
        raise AssertionError(
            "[IMPORT-PROOF] FAIL: daemon resolved OUTSIDE this worktree: "
            f"{resolved!r} (expected under {_REPO_ROOT + os.sep!r})"
        )


def _assert_tip_symbols() -> None:
    params = inspect.signature(POKService.upsert).parameters
    for name in ("intentional_supersede", "carries", "expected_target_body"):
        if name not in params:
            raise AssertionError(
                "[TIP-SYMBOL] FAIL: POKService.upsert has no "
                f"{name!r} parameter (signature: {sorted(params)}) — this "
                "tree predates the fold change"
            )
    from daemon.services.pok_service import AskUpsertOutcome
    if "fold_target_body" not in AskUpsertOutcome.__dataclass_fields__:
        raise AssertionError(
            "[TIP-SYMBOL] FAIL: AskUpsertOutcome has no 'fold_target_body' "
            "field — this tree predates the fold change"
        )


@pytest.fixture(scope="session", autouse=True)
def _import_proof_session():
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

#: The TARGET row's body (the fold-from row) — lowercase, single-spaced.
TARGET_BODY = "the deploy gate runs first and the ledger appends the row"

#: A clause of the TARGET body the successor must still contain.
CARRY_CLAUSE = "the ledger appends the row"

#: The EXTRA fact the candidate adds (a superset of the target).
EXTRA_FACT = "the promotion waits for the soak"

#: BB-A / BB-C body — NON-normalized: mixed case + an internal double
#: space, NO leading/trailing whitespace. Provably non-normalized:
#: ``normalize_body(submitted) != submitted`` (see the assertion in
#: BB-A). Contains the carried fact ("The Ledger Appends The Row" is the
#: mixed-case rendering of the carry).
NON_NORMALIZED_BODY = (
    "The Deploy Gate Runs First  And The Ledger Appends The Row  "
    "And The Promotion Waits For The Soak"
)

#: BB-B body — the same facts, lowercase/single-spaced, WITH trailing
#: whitespace (3 spaces). The strip removes them.
TRAILING_WS_BODY = (
    "the deploy gate runs first and the ledger appends the row and the "
    "promotion waits for the soak   "
)

#: The judge's distinctive proposal text — must NEVER be stored on a
#: marker gate.
JUDGE_PROPOSAL = "JUDGE REWRITE: drop the ledger clause and invert the outcome"


def _sha256(text: str) -> str:
    """sha256 over the VERBATIM string's UTF-8 bytes — the service's
    ``content_hash`` convention (daemon/services/pok_service.py:218-220)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── the fixture bodies ────────────────────────────────────────────────────


@pytest.fixture()
def store():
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


def _install_judge(monkeypatch, gate_id: str = "g-bb", target_slug: str = "fold-01"):
    counter = {"n": 0}

    def _fake(**kwargs):
        counter["n"] += 1
        return GateVerdict(
            verdict="MERGE",
            family="redundancy",
            gate_id=f"{gate_id}#{counter['n']}",
            target_slug=target_slug,
            merge_kind="delta",
            proposed_body=JUDGE_PROPOSAL,
            proposed_body_sha256="deadbeef",
        )

    monkeypatch.setattr(pok_tools, "judge_pok_write", _fake)


def _enforce(monkeypatch, on: bool = True):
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
    return [
        r
        for r in _ledger(store)
        if "pok_fold_" in (r.judge_explanation or "")
    ]


def _assert_store_untouched(store, target: ProjectOperatingKnowledge) -> None:
    rows = _active_rows(store)
    assert [r.slug for r in rows] == ["fold-01"]
    assert rows[0].id == target.id
    assert rows[0].body == TARGET_BODY
    assert rows[0].content_sha256 == "x"
    assert rows[0].status == "active"
    assert len(_all_rows(store)) == 1
    assert len(_fold_refusal_rows(store)) == 0


def _mint_fold(tools, body: str, carries=None, slug: str = "fold-01"):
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


class TestFoldByteForByteLegs:
    """The DISCRIMINATING byte-for-byte (OS-GREEN) fold legs."""

    # ── BB-A ──────────────────────────────────────────────────────────────

    def test_bb_a_a_non_normalized_body_is_stored_byte_for_byte(
        self, store, monkeypatch
    ) -> None:
        """BB-A — the fold is stored byte-for-byte on a NON-normalized
        body (mixed case + an internal double space, NO leading/trailing
        whitespace).

        (i)  ``stored.body == submitted`` EXACTLY (string equality AND
             len equality);
        (ii) ``stored.content_sha256 == sha256(submitted)``;
        (iii) the fixture is provably non-normalized:
              ``normalize_body(submitted) != submitted`` — so any
              normalizing mutant (``.lower()``, ``split()``,
              ``normalize_body``) necessarily breaks (i) and (ii);
        (iv) explicit containment: the mixed case AND the internal double
             space SURVIVE in the stored body (so a ``.lower()`` mutant
             REDs on its own, and a ``split()`` mutant REDs on its own).
        Also: no refusal code, and the stored body contains the carried
        fact.
        """
        _assert_daemon_inside_repo()
        _assert_tip_symbols()
        # (iii) the fixture is provably non-normalized, up front.
        assert normalize_body(NON_NORMALIZED_BODY) != NON_NORMALIZED_BODY
        assert "  " in NON_NORMALIZED_BODY
        assert NON_NORMALIZED_BODY != NON_NORMALIZED_BODY.lower()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-bb-a")
        tools = _tools(store)
        submitted = NON_NORMALIZED_BODY
        out = _mint_fold(tools, body=submitted)
        assert out["action"] == "confirmation_required"
        assert "code" not in out
        assert _fold_refusal_rows(store) == []
        _assert_store_untouched(store, target)
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["written"] is True
        assert "code" not in answer
        successor = _active_rows(store)[0]
        # (i) BYTE-FOR-BYTE, case AND length.
        assert successor.body == submitted
        assert len(successor.body) == len(submitted)
        # (ii) the digest IS sha256 of the submitted string.
        assert successor.content_sha256 == _sha256(submitted)
        # (iv) the mixed case survived (a .lower() mutant REDs here).
        assert successor.body != successor.body.lower()
        assert "The" in successor.body
        assert "Deploy" in successor.body
        assert "Ledger" in successor.body
        # (iv) the internal double space survived (a split() mutant REDs here).
        assert "  " in successor.body
        # The carried fact survived (case-insensitively).
        assert fold_normalize(CARRY_CLAUSE) in fold_normalize(successor.body)
        assert "The Ledger Appends The Row" in successor.body
        # No refusal code anywhere on the round trip.
        assert not _fold_refusal_rows(store)
        # NOTHING else changed.
        assert len(_active_rows(store)) == 1
        assert len(_all_rows(store)) == 2
        ancestor = [r for r in _all_rows(store) if r.id == target.id][0]
        assert ancestor.status == "superseded"
        assert ancestor.body == TARGET_BODY
        assert ancestor.content_sha256 == "x"
        assert ancestor.superseded_by_id == successor.id
        assert successor.slug == "fold-01"
        assert successor.source_tier == "agent"
        assert successor.audience == "operation"
        assert successor.domain == "other"
        assert successor.pinned is False
        assert successor.disputed is False
        assert successor.status == "active"
        assert successor.created_by_agent == "developer"
        # The judge's rewrite was NEVER stored.
        assert JUDGE_PROPOSAL not in successor.body

    # ── BB-B ──────────────────────────────────────────────────────────────

    def test_bb_b_trailing_whitespace_is_stripped_with_correct_attribution(
        self, store, monkeypatch
    ) -> None:
        """BB-B — the DISCLOSED deviation, with the correct root cause.

        Observable contract:
          * ``stored.body == submitted.strip()``
          * ``stored.content_sha256 == sha256(stored.body)`` (integrity:
            the hash covers the exact stored string)
          * ``stored.content_sha256 != sha256(submitted)`` (the deviation)
          * the stored body carries NO trailing whitespace.

        Attribution (carried in this docstring, not asserted): the strip
        is applied by the TOOL layer at daemon/tools/pok.py:1914
        (``body=body.strip()``) when minting the pending; the service
        strip at daemon/services/pok_service.py:652 is REDUNDANT on this
        path (it only ever sees an already-stripped body). The leg pins
        the OBSERVABLE behaviour.

        BB-C is the CONTROL that stays GREEN under the tool-strip mutant
        (it has no trailing whitespace, so the tool strip is a no-op);
        BB-B is claimed to RED under that mutant — see the recipe note in
        the report (in practice the service strip at :652 compensates, so
        the tool-layer mutant alone is a NO-OP for BB-B's deviation
        asserts; both strips must be mutated to RED them).
        """
        _assert_daemon_inside_repo()
        _assert_tip_symbols()
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-bb-b")
        tools = _tools(store)
        submitted = TRAILING_WS_BODY
        assert submitted != submitted.strip()
        assert submitted.endswith("   ")
        out = _mint_fold(tools, body=submitted)
        assert out["action"] == "confirmation_required"
        assert "code" not in out
        assert _fold_refusal_rows(store) == []
        _assert_store_untouched(store, target)
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["written"] is True
        assert "code" not in answer
        successor = _active_rows(store)[0]
        # The observable contract.
        assert successor.body == submitted.strip()
        assert not successor.body.endswith("   ")
        assert not successor.body.endswith(" ")
        # Integrity: the hash covers the EXACT stored string.
        assert successor.content_sha256 == _sha256(successor.body)
        # The deviation, pinned.
        assert successor.content_sha256 != _sha256(submitted)
        assert _sha256(submitted) != _sha256(successor.body)
        # The stored body carries no trailing whitespace.
        assert successor.body == successor.body.rstrip()
        # NOTHING else changed.
        assert len(_active_rows(store)) == 1
        assert len(_all_rows(store)) == 2
        ancestor = [r for r in _all_rows(store) if r.id == target.id][0]
        assert ancestor.status == "superseded"
        assert ancestor.body == TARGET_BODY
        assert ancestor.content_sha256 == "x"
        assert ancestor.superseded_by_id == successor.id
        assert successor.slug == "fold-01"
        assert successor.source_tier == "agent"
        assert successor.audience == "operation"
        assert successor.domain == "other"
        assert successor.pinned is False
        assert successor.disputed is False
        assert successor.status == "active"
        assert successor.created_by_agent == "developer"
        assert not _fold_refusal_rows(store)
        assert JUDGE_PROPOSAL not in successor.body

    # ── BB-C ──────────────────────────────────────────────────────────────

    def test_bb_c_canonical_no_whitespace_case_stays_exact(
        self, store, monkeypatch
    ) -> None:
        """BB-C — the canonical no-whitespace case stays exact: a body
        with NO leading/trailing whitespace but WITH mixed case + internal
        double space.

        Asserts ``stored.body == submitted``, ``stored.content_sha256 ==
        sha256(submitted)`` and ``sha256(stored.body) == sha256(submitted)``
        (i.e. the hash covers the submitted string exactly when nothing is
        stripped). BB-C is the CONTROL that must stay GREEN under the
        tool-strip mutant (it has no trailing whitespace, so the tool strip
        is a no-op).
        """
        _assert_daemon_inside_repo()
        _assert_tip_symbols()
        assert normalize_body(NON_NORMALIZED_BODY) != NON_NORMALIZED_BODY
        assert not NON_NORMALIZED_BODY.startswith(" ")
        assert not NON_NORMALIZED_BODY.endswith(" ")
        _enforce(monkeypatch)
        target = _seed_target(store)
        _install_judge(monkeypatch, gate_id="g-bb-c")
        tools = _tools(store)
        submitted = NON_NORMALIZED_BODY
        out = _mint_fold(tools, body=submitted)
        assert out["action"] == "confirmation_required"
        assert "code" not in out
        assert _fold_refusal_rows(store) == []
        _assert_store_untouched(store, target)
        answer = tools[3].invoke(
            {"gate_id": out["gate_id"], "answer": "yes, confirmed"}
        )
        assert answer["written"] is True
        assert "code" not in answer
        successor = _active_rows(store)[0]
        # The hash covers the submitted string exactly when nothing is
        # stripped.
        assert successor.body == submitted
        assert len(successor.body) == len(submitted)
        assert successor.content_sha256 == _sha256(submitted)
        assert _sha256(successor.body) == _sha256(submitted)
        # Mixed case + internal double space survive (a normalizing mutant
        # REDs here).
        assert successor.body != successor.body.lower()
        assert "  " in successor.body
        assert "The" in successor.body
        assert "Deploy" in successor.body
        # The carried fact survived (case-insensitively).
        assert fold_normalize(CARRY_CLAUSE) in fold_normalize(successor.body)
        assert "The Ledger Appends The Row" in successor.body
        assert not _fold_refusal_rows(store)
        # NOTHING else changed.
        assert len(_active_rows(store)) == 1
        assert len(_all_rows(store)) == 2
        ancestor = [r for r in _all_rows(store) if r.id == target.id][0]
        assert ancestor.status == "superseded"
        assert ancestor.body == TARGET_BODY
        assert ancestor.content_sha256 == "x"
        assert ancestor.superseded_by_id == successor.id
        assert successor.slug == "fold-01"
        assert successor.source_tier == "agent"
        assert successor.audience == "operation"
        assert successor.domain == "other"
        assert successor.pinned is False
        assert successor.disputed is False
        assert successor.status == "active"
        assert successor.created_by_agent == "developer"
        assert JUDGE_PROPOSAL not in successor.body
