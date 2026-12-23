"""ROUND 3 (cycle-3 craft) — the tester-owned legs for the craft commit's
four dispositions: A7 (service + tool), A1 (the refusal-code families),
A4 (the no-delta verify-stamp separator).

TESTER-OWNED module. It deliberately does NOT import the developer's pack
(``tests/unit/tools/test_pok_gate_tool_unit.py``) nor round 1/2/3's
modules — every fixture here is local, so a failure is attributable to
THIS module's legs alone.

WHAT THIS MODULE PINS (measured first, then pinned — see the MEASURED
block in each leg's docstring):

  A7-service — ``POKService.upsert(intentional_supersede=True, slug="")``
    raises ``pok_slug_invalid`` (the slug guard at
    daemon/services/pok_service.py:590-594 fires BEFORE the fold guard at
    :638-647) and writes NOTHING — and the SERVICE writes NO ledger row
    (the ledger is the TOOL layer's). This DEVIATES from the leader's
    brief, which expected ``pok_fold_no_target`` + a ``verdict="REJECT"``
    ledger row at the service level; the deviation is REPORTED, not
    papered over.

  A7-tool — the A7 early-return guard at daemon/tools/pok.py:2129-2134
    (``if not candidate_slug:`` → ``_err("pok_fold_no_target", ...)``)
    refuses a marker gate whose outcome carries an empty candidate slug,
    and writes NOTHING — and journals NO ledger row (measured: the guard
    returns BEFORE ``_append_verdict_row``). The guard is DEFENSIVE: the
    service refuses an empty slug first, so the guard is only reachable
    by doctoring the outcome the service hands back (that is the seam
    this leg uses).

  A1 — ``_FOLD_REFUSAL_CODES`` (5 codes) and ``_FOLD_SPENT_SUFFIX_CODES``
    (the same minus ``pok_fold_target_changed``) are the declared
    frozensets, their difference is EXACTLY ``{"pok_fold_target_changed"}``,
    and the reverse difference is EMPTY — plus the cross-check that every
    declared code is a literal the SERVICE actually raises.

  A4 — the no-delta verify-stamp suffix is joined to the verdict
    explanation with EXACTLY ONE ``" - "`` separator: the ADMISSION
    ledger row's ``judge_explanation`` carries no doubled ``" -  - "``
    and names the stamp once, with the two substrings the developer's L9
    checks (``"verify_count"`` and ``"gate corroboration"``).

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
import pathlib
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

import daemon  # noqa: F401 — the import-proof subject
import daemon.repositories.pok.models  # noqa: F401 — register the POK tables
import daemon.services.pok_service  # noqa: F401 — the A1 source cross-check
from daemon.models.app_settings import AppSetting
from daemon.repositories.pok.models import (
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.repositories.pok.repository import POKRepository
from daemon.services.pok_gate import GateVerdict
from daemon.services.pok_service import AskUpsertOutcome, POKError, POKService
from daemon.tools import pok as pok_tools
from daemon.tools.pok import create_pok_tools

# ── the import proof ──────────────────────────────────────────────────────

#: THIS file lives at <repo>/tests/unit/tools/test_pok_fold_craft_cycle3_tester.py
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

#: The TARGET row's body (the fold-from row).
TARGET_BODY = "the deploy gate runs first and the ledger appends the row"

#: A clause of the TARGET body the successor must still contain.
CARRY_CLAUSE = "the ledger appends the row"

#: The CANDIDATE body — the TARGET's facts PLUS a new one (a superset).
CANDIDATE_BODY = (
    "the deploy gate runs first and the ledger appends the row and the "
    "promotion waits for the soak"
)

#: The judge's distinctive proposal text.
JUDGE_PROPOSAL = "JUDGE REWRITE: drop the ledger clause and invert the outcome"

#: A NON-EMPTY verdict explanation — the joiner in ``_append_verdict_row``
#: (:1717-1722) only adds the ``" - "`` separator when the verdict HAS an
#: explanation, so the A4 leg needs one to exercise the separator.
JUDGE_EXPLANATION = "the judge says the fact is already carried by the active row"

#: The five fold-refusal codes the craft commit centralised
#: (daemon/tools/pok.py:382-388).
EXPECTED_REFUSAL_CODES = frozenset(
    {
        "pok_fold_carries_required",
        "pok_fold_no_target",
        "pok_fold_carry_not_in_target",
        "pok_fold_fact_loss",
        "pok_fold_target_changed",
    }
)

#: The four codes that do NOT already carry the service's "gate is spent"
#: suffix (daemon/tools/pok.py:393-395).
EXPECTED_SPENT_SUFFIX_CODES = EXPECTED_REFUSAL_CODES - {"pok_fold_target_changed"}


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


def _install_judge(
    monkeypatch,
    gate_id: str = "g-c3",
    target_slug: str = "fold-01",
    merge_kind: str = "delta",
    explanation: str = "",
):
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
            explanation=explanation,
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


# ═══════════════════════════════════════════════════════════════════════════
# the legs
# ═══════════════════════════════════════════════════════════════════════════


class TestCycle3CraftLegs:
    """The cycle-3 craft legs: A7 (service + tool), A1, A4."""

    # ── A7 — SERVICE level ────────────────────────────────────────────────

    def test_a7_service_an_empty_slug_on_a_marker_fold_refuses_pok_slug_invalid(
        self, store
    ) -> None:
        """A7-service — MEASURED: a marker fold with an EMPTY slug is
        refused by the SLUG guard, not by the fold guard.

        MEASURED (probe, no mutation): the raised code is
        ``pok_slug_invalid`` with the message "slug must match
        [a-z0-9-]+ (kebab-case, lowercase)" — raised at
        daemon/services/pok_service.py:591-594, which runs BEFORE the
        fold guard at :638-647. NOTHING is written, and the SERVICE
        writes NO ledger row (the write-gate ledger is the TOOL layer's).

        DEVIATION from the leader's brief (which expected
        ``pok_fold_no_target`` + a ``verdict="REJECT"`` ledger row at the
        service level): the code is ``pok_slug_invalid`` and there is NO
        ledger row. Pinned as measured — reported, not papered over.
        """
        _assert_daemon_inside_repo()
        _assert_tip_symbols()
        target = _seed_target(store)
        svc = POKService(store)
        with pytest.raises(POKError) as excinfo:
            svc.upsert(
                project_id="p1",
                slug="",
                body=CANDIDATE_BODY,
                reason="the invariant",
                agent_id="developer",
                intentional_supersede=True,
                carries=[CARRY_CLAUSE],
            )
        # The MEASURED code (NOT pok_fold_no_target).
        assert excinfo.value.code == "pok_slug_invalid"
        assert "slug must match" in excinfo.value.message
        # NOTHING was written: the seeded target is untouched.
        rows = _active_rows(store)
        assert [r.slug for r in rows] == ["fold-01"]
        assert rows[0].id == target.id
        assert rows[0].body == TARGET_BODY
        assert rows[0].content_sha256 == "x"
        assert rows[0].status == "active"
        assert len(_all_rows(store)) == 1
        # NO ledger row: the service writes none (the TOOL layer does).
        assert _ledger(store) == []
        assert _fold_refusal_rows(store) == []

    # ── A7 — TOOL level ───────────────────────────────────────────────────

    def test_a7_tool_an_empty_candidate_slug_on_a_marker_gate_refuses(
        self, store, monkeypatch
    ) -> None:
        """A7-tool — the A7 early-return guard at
        daemon/tools/pok.py:2129-2134 refuses a marker gate whose OUTCOME
        carries an empty candidate slug.

        MEASURED: the tool returns ``code == "pok_fold_no_target"`` with
        the message "intentional_supersede requires a non-empty candidate
        slug (the candidate's own ACTIVE row is the fold source)", and
        NOTHING is written. The guard is DEFENSIVE — the service refuses
        an empty slug first (see the A7-service leg) — so it is only
        reachable by doctoring the outcome the SERVICE hands back; the
        pending does NOT capture the outcome, so this seam (the service's
        return value) is the only one.

        MEASURED: the refusal journals NO ledger row (the guard returns
        BEFORE ``_append_verdict_row``) — an UNJOURNALLED refusal, which
        is reported here as a FINDING, not fixed.
        """
        _assert_daemon_inside_repo()
        _assert_tip_symbols()
        target = _seed_target(store)
        _enforce(monkeypatch)
        _install_judge(monkeypatch, gate_id="g-c3-a7")
        tools = _tools(store)

        def _doctored(self, **kwargs):
            """The outcome the service hands back, with the A7 premise:
            an EMPTY candidate slug."""
            return AskUpsertOutcome(
                action="merge",
                gate_id="g-c3-a7",
                verdict=GateVerdict(
                    verdict="MERGE",
                    family="redundancy",
                    gate_id="g-c3-a7",
                    target_slug="fold-01",
                    merge_kind="delta",
                    proposed_body=JUDGE_PROPOSAL,
                    proposed_body_sha256="deadbeef",
                ),
                merge_target_slug="fold-01",
                merge_target_body=TARGET_BODY,
                merge_kind="delta",
                proposed_body=JUDGE_PROPOSAL,
                candidate_body=CANDIDATE_BODY,
                candidate_slug="",
            )

        monkeypatch.setattr(pok_tools.POKService, "upsert", _doctored)
        out = tools[0].invoke(
            {
                "slug": "fold-01",
                "body": CANDIDATE_BODY,
                "reason": "the invariant",
                "intentional_supersede": True,
                "carries": [CARRY_CLAUSE],
            }
        )
        # The typed refusal, with the guard's own wording.
        assert out["code"] == "pok_fold_no_target"
        assert "requires a non-empty candidate slug" in out["error"]
        # NOTHING was written.
        rows = _active_rows(store)
        assert [r.slug for r in rows] == ["fold-01"]
        assert rows[0].id == target.id
        assert rows[0].body == TARGET_BODY
        assert rows[0].content_sha256 == "x"
        assert len(_all_rows(store)) == 1
        # MEASURED: the refusal is NOT journaled (a FINDING, not fixed).
        assert _ledger(store) == []
        assert _fold_refusal_rows(store) == []

    # ── A1 — the refusal-code families ────────────────────────────────────

    def test_a1_the_fold_refusal_code_families_are_the_declared_frozensets(
        self,
    ) -> None:
        """A1 — the centralised fold-refusal code families.

        ``_FOLD_REFUSAL_CODES`` (daemon/tools/pok.py:382-388) is the
        frozenset of the FIVE codes the fold guard raises, and
        ``_FOLD_SPENT_SUFFIX_CODES`` (:393-395) is the same set minus the
        one code that already carries the service's "gate is spent"
        suffix. Their difference is EXACTLY
        ``{"pok_fold_target_changed"}`` and the REVERSE difference is
        EMPTY.

        Cross-check: every declared code is a literal the SERVICE
        actually raises (so the constant cannot rot into a stale set).
        """
        _assert_daemon_inside_repo()
        _assert_tip_symbols()
        refusal_codes = pok_tools._FOLD_REFUSAL_CODES
        spent_codes = pok_tools._FOLD_SPENT_SUFFIX_CODES
        # The DECLARED families.
        assert isinstance(refusal_codes, frozenset)
        assert isinstance(spent_codes, frozenset)
        assert refusal_codes == EXPECTED_REFUSAL_CODES
        assert len(refusal_codes) == 5
        assert spent_codes == EXPECTED_SPENT_SUFFIX_CODES
        assert len(spent_codes) == 4
        # The DIFFERENCE invariant the module-level assert
        # (daemon/tools/pok.py:399-402) guards.
        assert refusal_codes - spent_codes == {"pok_fold_target_changed"}
        assert spent_codes - refusal_codes == frozenset()
        # The spent-suffix family is a SUBSET of the refusal family (the
        # tool-layer suffix is only added to codes the guard raises).
        assert spent_codes <= refusal_codes
        # Cross-check: every declared code is a literal the SERVICE raises.
        service_src = pathlib.Path(
            daemon.services.pok_service.__file__
        ).read_text(encoding="utf-8")
        for code in sorted(refusal_codes):
            assert f'"{code}"' in service_src, (
                f"{code} is declared in _FOLD_REFUSAL_CODES but the service "
                "never raises it"
            )
        # Both constants are actually USED by the tool layer.
        tool_src = pathlib.Path(pok_tools.__file__).read_text(encoding="utf-8")
        assert "_FOLD_REFUSAL_CODES" in tool_src
        assert "_FOLD_SPENT_SUFFIX_CODES" in tool_src

    # ── A4 — the no-delta verify-stamp separator ──────────────────────────

    def test_a4_the_no_delta_verify_stamp_suffix_uses_exactly_one_separator(
        self, store, monkeypatch
    ) -> None:
        """A4 — the no-delta verify-stamp suffix is joined to the verdict
        explanation with EXACTLY ONE ``" - "`` separator.

        The joiner in ``_append_verdict_row``
        (daemon/tools/pok.py:1717-1722) adds exactly one
        ``f"{_explanation} - {explanation_suffix}"``; the suffix itself
        (``_NO_DELTA_VERIFY_STAMP_SUFFIX``, :407-410) carries NO leading
        separator. BEFORE the craft commit the suffix carried its own
        leading ``" - "`` → the row's ``judge_explanation`` read
        ``"... -  - the target's verify_count ..."``.

        The setup mirrors the developer's L9 (read, not imported): a
        seeded ACTIVE merge target, a ``no_delta`` MERGE verdict with a
        NON-EMPTY explanation, and a write to a DIFFERENT slug (the
        insert leg, which consults the gate at
        daemon/services/pok_service.py:840).
        """
        _assert_daemon_inside_repo()
        _assert_tip_symbols()
        target = _seed_target(store, slug="stamp-01")
        _enforce(monkeypatch)
        _install_judge(
            monkeypatch,
            gate_id="g-c3-a4",
            target_slug="stamp-01",
            merge_kind="no_delta",
            explanation=JUDGE_EXPLANATION,
        )
        tools = _tools(store)
        out = tools[0].invoke(
            {"slug": "stamp-02", "body": "the same fact", "reason": "the invariant"}
        )
        assert out["action"] == "merged"
        assert out["executed"] is False
        # The stamp STILL happens (the design of record mandates it).
        stamped = POKRepository(store).get(target.id)
        assert (stamped.verify_count or 0) >= 1
        # NO new row: the no_delta merge writes no row.
        assert [r.slug for r in _active_rows(store)] == ["stamp-01"]
        assert len(_all_rows(store)) == 1
        # The ADMISSION ledger row names the stamp and its basis.
        admission = [
            r
            for r in _ledger(store)
            if r.phase == "ADMISSION" and r.gate_id.startswith("g-c3-a4")
        ]
        assert admission
        explanation = admission[0].judge_explanation or ""
        # EXACTLY ONE separator: the doubled form is ABSENT.
        assert " -  - " not in explanation
        # The suffix rides behind exactly one separator.
        assert " - the target's verify_count was stamped by this merge" in explanation
        assert explanation.count(" - ") == 1
        # The two substrings the developer's L9 checks.
        assert "verify_count" in explanation
        assert "gate corroboration" in explanation
        # The verdict's own explanation is still there.
        assert JUDGE_EXPLANATION in explanation
        # The full expected shape, byte for byte.
        assert explanation == (
            f"{JUDGE_EXPLANATION} - the target's verify_count was stamped "
            "by this merge (gate corroboration, amendments section 6)"
        )
