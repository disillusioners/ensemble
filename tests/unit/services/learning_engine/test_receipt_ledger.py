"""Phase 4's LEDGER half — the receipt, the seams, the join, the
coverage count and the counted drop.

Gates proved here:

* **G4.5** — the admission OMISSION RECEIPT: ``admit_view`` returns a
  receipt naming the OMITTED SLUGS (not merely a count), the receipt's
  length equals ``result.omitted`` exactly, and every receipt entry
  carries one of the three RETRIEVAL-OMISSION reason tokens. The token
  vocabulary is asserted DISJOINT from Phase 2's write-gate lexemes
  (one label, one population).
* **G4.2** — the seams: a ledger row written by the context seam and
  by the ari seam carries the RECEIVING INSTANCE'S id (EQUALITY, not
  presence) and the injected slug.
* **G4.3** — the join: ``query_ledger`` gains an ``instance_id`` filter;
  the real column set is ``(instance_id, candidate_slug, created_at)``
  (there is NO ``injected_at`` column in this tree — a RETRIEVAL row's
  ``created_at`` IS the injection time).
* **G4.4** — the ALTER costs NO new writes: a REAL A/B against the
  pre-change bytes (``git show 856e9944f:...``), each side carrying a
  ``__file__`` proof of which copy ran.
* **G4.8** — the ledger READ surface: ``count_ledger_instance_coverage``
  returns ``(rows_with_non_null_instance_id, total_rows)`` over the
  half-open window ``[since, until)``.
* **G4.12** — the counted drop: a forced ``append_ledger`` raise leaves
  the POK block UNCHANGED, leaves the query read working, records
  EXACTLY ONE counted drop (a DELTA, not an absolute), and propagates
  ZERO exceptions.

Fence discipline: throwaway in-memory SQLite engines only (StaticPool so
the seams' ``asyncio.to_thread`` reads see the same DB). No daemon
boot, no InstanceManager, no live store, no network.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

from daemon.repositories.pok.models import (
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.repositories.pok.repository import POKRepository
from daemon.services.learning_engine.signals import (
    PUBLISHED_REFUSAL_REASON_LEXEMES,
)
from daemon.services.pok_injection import (
    POK_OMISSION_RECEIPT_MAX_ENTRIES,
    POK_RETRIEVAL_OMISSION_REASONS,
    RETRIEVAL_APPEND_DROP_APPEND_FAILED,
    RETRIEVAL_APPEND_DROP_RECEIPT_UNBUILDABLE,
    AdmissionResult,
    OmissionReceipt,
    admit_view,
    make_retrieval_recorder,
    render_pok_block,
    retrieval_append_drop_modes,
    retrieval_append_drops,
)
from daemon.services.pok_service import (
    POK_BLOCK_MAX_CHARS,
    POK_BLOCK_MAX_ENTRIES,
    POKService,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
NOW = datetime(2026, 11, 24, 0, 0, tzinfo=timezone.utc)

#: The pre-change baseline commit for the G4.4 A/B.
PRECHANGE_COMMIT = "856e9944f"
PRECHANGE_SOURCE = "daemon/services/pok_injection.py"


# ── fixtures ──────────────────────────────────────────────────────────


def _mem_engine():
    """An in-memory SQLite engine usable from the seams' worker thread."""
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


@pytest.fixture()
def engine():
    """A fenced engine carrying the POK tables AND the write-gate ledger."""
    eng = _mem_engine()
    SQLModel.metadata.create_all(
        eng,
        tables=[
            ProjectOperatingKnowledge.__table__,
            ProjectOperatingKnowledgeEmbedding.__table__,
            POKWriteGateLedger.__table__,
        ],
    )
    return eng


@pytest.fixture()
def repo(engine) -> POKRepository:
    return POKRepository(engine)


def _row(slug: str, body: str = "a short body") -> ProjectOperatingKnowledge:
    return ProjectOperatingKnowledge(
        project_id="p1",
        slug=slug,
        body=body,
        content_sha256=f"{slug}" * 8,
        created_by_agent="d",
        audience="both",
    )


def _rows(n: int) -> list[ProjectOperatingKnowledge]:
    """N ACTIVE, visible rows — each in its OWN family.

    The slug shape matters: the house family pattern is
    ``^([a-z][a-z0-9]*(?:-[a-z][a-z0-9]*)*)-(\\d{2})-(.+)$``, so a
    shared prefix (``demo-00-entry``, ``demo-01-entry``) would put
    every row in ONE family — one atomic unit, not N units — and the
    overflow fixture would measure the wrong thing. ``famNN-01-entry``
    gives N distinct single-member families.
    """
    return [_row(f"fam{i:02d}-01-entry") for i in range(n)]


def _ledger_rows(repo: POKRepository) -> list[POKWriteGateLedger]:
    return repo.query_ledger("p1", limit=None)


# ── G4.5 — the omission receipt ───────────────────────────────────────


class TestOmissionReceipt:
    def test_the_overflowing_view_yields_a_receipt(self) -> None:
        """MUTATION (return an empty receipt): the assertion fails ⇒ red.

        The fixture exceeds ``POK_BLOCK_MAX_ENTRIES`` (8), so the
        ranked tail is omitted.
        """
        result = admit_view(_rows(12), agent_id="worker", now=NOW)
        assert result.omitted > 0, "the fixture must overflow the budget"
        assert result.omissions, "the receipt must not be empty"

    def test_the_receipt_names_the_omitted_slugs(self) -> None:
        """MUTATION (carry a count instead of the slugs): red.

        The receipt names the OMITTED SLUGS — the identity of what was
        left out, not merely how many.
        """
        rows = _rows(12)
        result = admit_view(rows, agent_id="worker", now=NOW)
        admitted = {e.row.slug for e in result.entries}
        omitted_slugs = {r.slug for r in result.omissions}
        assert omitted_slugs, "the receipt must name the omitted slugs"
        assert not (omitted_slugs & admitted), (
            "an omitted slug must not also be admitted"
        )
        # Every omitted slug is a real row of the fixture.
        all_slugs = {r.slug for r in rows}
        assert omitted_slugs <= all_slugs

    def test_the_receipt_respects_the_declared_cap(self) -> None:
        """MUTATION (unbound the array): the assertion fails ⇒ red.

        AN UNBOUNDED SLUG ARRAY ON THE SHARED INJECTION PATH IS A
        DEFECT (G4.5) — the named list is capped at the DECLARED
        maximum.
        """
        result = admit_view(_rows(12), agent_id="worker", now=NOW)
        assert len(result.omissions) <= POK_OMISSION_RECEIPT_MAX_ENTRIES

    def test_the_receipt_count_matches_the_omitted_count(self) -> None:
        """MUTATION (drop a receipt entry): the counts differ ⇒ red.

        The amended invariant: the named list PLUS the remainder
        equals the exact omitted count.
        """
        result = admit_view(_rows(12), agent_id="worker", now=NOW)
        assert (
            len(result.omissions) + result.omissions_remaining
            == result.omitted
        )

    def test_a_fixture_beyond_the_cap_keeps_the_exact_count(self) -> None:
        """The "and N more" path — a fixture that EXCEEDS the cap.

        MUTATION (drop the remainder): the counts differ ⇒ red.
        """
        result = admit_view(_rows(30), agent_id="worker", now=NOW)
        assert result.omitted > POK_OMISSION_RECEIPT_MAX_ENTRIES, (
            "the fixture must overflow the CAP, not just the budget"
        )
        assert len(result.omissions) == POK_OMISSION_RECEIPT_MAX_ENTRIES
        assert result.omissions_remaining == (
            result.omitted - POK_OMISSION_RECEIPT_MAX_ENTRIES
        )
        assert (
            len(result.omissions) + result.omissions_remaining
            == result.omitted
        )

    def test_every_receipt_entry_carries_a_known_reason_token(self) -> None:
        """MUTATION (invent a token): the assertion fails ⇒ red."""
        result = admit_view(_rows(12), agent_id="worker", now=NOW)
        assert result.omissions
        for receipt in result.omissions:
            assert receipt.reason in POK_RETRIEVAL_OMISSION_REASONS, receipt

    def test_the_first_omitted_unit_is_the_over_budget_one(self) -> None:
        """MINOR-3 (i) — POSITIONAL: the FIRST omitted unit is the one
        the budget rejected.

        MUTATION (swap the two tail tokens): this fails ⇒ red. A
        membership check alone cannot see the swap.
        """
        result = admit_view(_rows(12), agent_id="worker", now=NOW)
        assert result.omissions
        assert result.omissions[0].reason == "pok_view_unit_over_budget", (
            result.omissions[0]
        )

    def test_every_unit_after_the_cut_is_the_tail_token(self) -> None:
        """MINOR-3 (i) — POSITIONAL: every unit AFTER the cut carries
        the tail token, and no admitted-side position is receipted.

        MUTATION (swap the two tail tokens): this fails ⇒ red.
        """
        result = admit_view(_rows(12), agent_id="worker", now=NOW)
        assert len(result.omissions) > 1, result.omissions
        after_cut = result.omissions[1:]
        assert after_cut, "the fixture must overflow past the first omission"
        for receipt in after_cut:
            assert receipt.reason == "pok_view_tail_after_cut", receipt

    def test_each_reason_token_has_exactly_one_mint_site(self) -> None:
        """MINOR-3 (ii) — the mint sites are pinned STRUCTURALLY.

        Each token literal must appear in ``pok_injection.py`` as a
        string CONSTANT exactly TWICE: once in the vocabulary tuple,
        once at its single mint site. A typo at a mint site (the
        literal no longer matches), a swapped pair, or a SECOND mint
        all break the count.

        MUTATION (retype a mint site's literal / add a second mint): red.

        Note the third token's mint site is documented UNREACHABLE
        today (see the vocabulary comment in the module): the count is
        still asserted, because the site EXISTS and must stay correct.
        """
        import ast
        from pathlib import Path as _Path

        import daemon.services.pok_injection as _injection_mod

        source_path = _Path(_injection_mod.__file__)
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        literals: dict[str, int] = {token: 0 for token in POK_RETRIEVAL_OMISSION_REASONS}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value in literals:
                    literals[node.value] += 1
        assert literals == {token: 2 for token in POK_RETRIEVAL_OMISSION_REASONS}, (
            literals
        )

    def test_the_reason_vocabulary_is_closed(self) -> None:
        """MUTATION (add a fourth token): the equality fails ⇒ red."""
        assert set(POK_RETRIEVAL_OMISSION_REASONS) == {
            "pok_view_unit_over_budget",
            "pok_view_tail_after_cut",
            "pok_view_family_remainder",
        }

    def test_the_omission_vocabulary_is_disjoint_from_the_write_gate_lexemes(
        self,
    ) -> None:
        """ONE LABEL, ONE POPULATION — the two vocabularies must never
        share a label.

        These are RETRIEVAL-OMISSION tokens (what the view left out);
        Phase 2's are WRITE-GATE refusal lexemes (why a write was
        refused). A shared label would merge two populations.
        """
        omission = set(POK_RETRIEVAL_OMISSION_REASONS)
        write_gate = set(PUBLISHED_REFUSAL_REASON_LEXEMES)
        assert omission & write_gate == set(), (
            f"shared label(s): {sorted(omission & write_gate)}"
        )

    def test_the_char_budget_overflow_is_receipted(self) -> None:
        """MUTATION (ignore the char budget): the assertion fails ⇒ red.

        Four rows with long bodies overflow ``POK_BLOCK_MAX_CHARS``
        (2,900) before the entry cap is reached.
        """
        long_body = "x" * 1200
        rows = [_row(f"fam{i:02d}-01-entry", long_body) for i in range(4)]
        result = admit_view(rows, agent_id="worker", now=NOW)
        assert result.omitted > 0
        assert (
            len(result.omissions) + result.omissions_remaining
            == result.omitted
        )
        assert {r.reason for r in result.omissions} <= set(
            POK_RETRIEVAL_OMISSION_REASONS
        )

    def test_a_view_that_fits_yields_no_receipt(self) -> None:
        """MUTATION (always receipt): the assertion fails ⇒ red."""
        result = admit_view(_rows(3), agent_id="worker", now=NOW)
        assert result.omitted == 0
        assert result.omissions == []
        assert result.omissions_remaining == 0

    def test_the_receipt_is_not_a_durable_row(self) -> None:
        """The receipt is a RETURN VALUE — it writes nothing.

        The ledger holds the RETRIEVAL rows of the ADMITTED entries
        (the capture hook, unchanged); NO row exists for an OMITTED
        unit. The receipt is not persisted.

        MUTATION (persist the receipt): the row set differs ⇒ red.
        """
        repo = POKRepository(_mem_engine())
        SQLModel.metadata.create_all(
            repo._engine,
            tables=[POKWriteGateLedger.__table__],
        )
        result = admit_view(
            _rows(12),
            agent_id="worker",
            now=NOW,
            on_retrieval=make_retrieval_recorder(repo, "p1"),
        )
        assert result.omissions
        rows = repo.query_ledger("p1", phase="RETRIEVAL", limit=None)
        assert len(rows) == len(result.entries)
        admitted = {e.row.slug for e in result.entries}
        assert {r.candidate_slug for r in rows} == admitted
        omitted = {r.slug for r in result.omissions}
        assert not ({r.candidate_slug for r in rows} & omitted)

    def test_the_receipt_is_a_frozen_dataclass(self) -> None:
        """MUTATION (make it mutable): the assertion fails ⇒ red."""
        receipt = OmissionReceipt(slug="s", reason="pok_view_tail_after_cut")
        with pytest.raises(Exception):
            receipt.slug = "other"  # type: ignore[misc]

    def test_the_admission_result_carries_the_omissions_field(self) -> None:
        """MUTATION (rename the field): the attribute is missing ⇒ red."""
        result = AdmissionResult()
        assert result.omissions == []
        assert result.omissions_remaining == 0

    def test_the_cap_is_declared_and_bounded(self) -> None:
        """MUTATION (raise or remove the cap): the assertion fails ⇒ red.

        The cap is T4.2's to fix and it is FIXED here: a module
        constant, positive, and finite.
        """
        assert isinstance(POK_OMISSION_RECEIPT_MAX_ENTRIES, int)
        assert 0 < POK_OMISSION_RECEIPT_MAX_ENTRIES < 1000


# ── G4.2 — the seams carry the receiving instance id ──────────────────


class _FakeInstanceRepo:
    def __init__(self) -> None:
        self.metadata: dict = {}

    def get(self, iid):
        return SimpleNamespace(instance_metadata=self.metadata)

    def set_metadata(self, iid, key, value):
        self.metadata[key] = value


class _FakeProjectRepo:
    def get(self, pid):
        return SimpleNamespace(name="proj-one")


class _FakeManager:
    def __init__(self, engine, instance_repo) -> None:
        self._engine = engine
        self._instance_repository = instance_repo
        self._project_repository = _FakeProjectRepo()
        self.injections: list[tuple[str, str, str | None]] = []

    def set_injection(self, iid, content, source=None):
        self.injections.append((iid, content, source))


@pytest.mark.asyncio
async def test_the_context_seam_ledger_row_carries_the_receiving_instance_id(
    engine,
) -> None:
    """G4.2 — EQUALITY, not presence.

    MUTATION (drop the instance id): the equality fails ⇒ red.
    """
    from daemon.services.pok_context import _maybe_pok_context_message

    service = POKService(engine)
    service.upsert(
        project_id="p1",
        slug="demo-01-entry",
        body="The body of the injected entry.",
        audience="both",
        agent_id="developer",
    )

    instance_repo = _FakeInstanceRepo()
    manager = _FakeManager(engine, instance_repo)
    agent_meta = SimpleNamespace(id="worker")

    message = await _maybe_pok_context_message(
        "inst-context-1",
        "p1",
        agent_meta,
        manager,
        instance_repo,
        "",
    )
    assert message is not None, "the seam must have built a block"

    rows = POKRepository(engine).query_ledger("p1", phase="RETRIEVAL", limit=None)
    assert rows, "the seam must have written a RETRIEVAL row"
    assert rows[0].instance_id == "inst-context-1"
    assert rows[0].candidate_slug == "demo-01-entry"


@pytest.mark.asyncio
async def test_the_ari_seam_ledger_row_carries_the_receiving_instance_id(
    engine,
) -> None:
    """G4.2 — EQUALITY on the ari seam too.

    MUTATION (drop the instance id): the equality fails ⇒ red.
    """
    from daemon.services.pok_ari_seam import maybe_inject_ari_pok_block

    service = POKService(engine)
    service.upsert(
        project_id="p1",
        slug="demo-01-entry",
        body="The body of the injected entry.",
        audience="operation",
        agent_id="devops",
    )

    instance_repo = _FakeInstanceRepo()
    manager = _FakeManager(engine, instance_repo)

    await maybe_inject_ari_pok_block(
        manager=manager,
        current_instance_id="inst-ari-1",
        caller_agent_id="ari",
        project_id="p1",
    )
    assert manager.injections, "the ari seam must have injected a block"

    rows = POKRepository(engine).query_ledger("p1", phase="RETRIEVAL", limit=None)
    assert rows, "the seam must have written a RETRIEVAL row"
    assert rows[0].instance_id == "inst-ari-1"
    assert rows[0].candidate_slug == "demo-01-entry"


# ── G4.3 — the join ───────────────────────────────────────────────────


class TestTheJoin:
    def test_the_instance_filter_finds_the_rows_of_one_instance(
        self, engine
    ) -> None:
        """MUTATION (ignore the filter): the row set differs ⇒ red."""
        repo = POKRepository(engine)
        repo.append_ledger(
            POKWriteGateLedger(
                project_id="p1",
                phase="RETRIEVAL",
                entry_id="e1",
                candidate_slug="demo-01-entry",
                source="injection",
                instance_id="inst-1",
            )
        )
        repo.append_ledger(
            POKWriteGateLedger(
                project_id="p1",
                phase="RETRIEVAL",
                entry_id="e2",
                candidate_slug="demo-02-entry",
                source="injection",
                instance_id="inst-2",
            )
        )
        mine = repo.query_ledger("p1", phase="RETRIEVAL", instance_id="inst-1")
        assert len(mine) == 1
        assert mine[0].candidate_slug == "demo-01-entry"
        assert mine[0].instance_id == "inst-1"

    def test_an_instance_that_received_nothing_has_no_rows(
        self, engine
    ) -> None:
        """MUTATION (return every row): the count differs ⇒ red."""
        repo = POKRepository(engine)
        repo.append_ledger(
            POKWriteGateLedger(
                project_id="p1",
                phase="RETRIEVAL",
                entry_id="e1",
                candidate_slug="demo-01-entry",
                source="injection",
                instance_id="inst-1",
            )
        )
        assert repo.query_ledger("p1", phase="RETRIEVAL", instance_id="inst-none") == []

    def test_the_real_column_set_is_instance_slug_created_at(
        self, engine
    ) -> None:
        """The join reads the REAL columns — there is NO ``injected_at``.

        MUTATION (invent an ``injected_at`` column): red.
        """
        repo = POKRepository(engine)
        repo.append_ledger(
            POKWriteGateLedger(
                project_id="p1",
                phase="RETRIEVAL",
                entry_id="e1",
                candidate_slug="demo-01-entry",
                source="injection",
                instance_id="inst-1",
            )
        )
        row = repo.query_ledger("p1", phase="RETRIEVAL", instance_id="inst-1")[0]
        assert row.instance_id == "inst-1"
        assert row.candidate_slug == "demo-01-entry"
        assert isinstance(row.created_at, str) and row.created_at
        assert not hasattr(row, "injected_at")

    def test_the_filter_is_additive(self, engine) -> None:
        """MUTATION (change the default behaviour): the rows differ ⇒ red.

        With no ``instance_id`` filter the read surface is unchanged.
        """
        repo = POKRepository(engine)
        repo.append_ledger(
            POKWriteGateLedger(
                project_id="p1",
                phase="RETRIEVAL",
                entry_id="e1",
                candidate_slug="demo-01-entry",
                source="injection",
                instance_id="inst-1",
            )
        )
        assert len(repo.query_ledger("p1", phase="RETRIEVAL")) == 1


# ── G4.8 — the coverage count ────────────────────────────────────────


class TestCoverageCount:
    def _seed(self, repo: POKRepository) -> None:
        repo.append_ledger(
            POKWriteGateLedger(
                project_id="p1",
                phase="RETRIEVAL",
                entry_id="e1",
                candidate_slug="demo-01-entry",
                source="injection",
                instance_id="inst-1",
                created_at="2026-12-01T00:00:00+00:00",
            )
        )
        repo.append_ledger(
            POKWriteGateLedger(
                project_id="p1",
                phase="RETRIEVAL",
                entry_id="e2",
                candidate_slug="demo-02-entry",
                source="injection",
                instance_id=None,
                created_at="2026-12-02T00:00:00+00:00",
            )
        )
        repo.append_ledger(
            POKWriteGateLedger(
                project_id="p1",
                phase="RETRIEVAL",
                entry_id="e3",
                candidate_slug="demo-03-entry",
                source="query",
                instance_id="inst-2",
                created_at="2026-12-01T12:00:00+00:00",
            )
        )
        repo.append_ledger(
            POKWriteGateLedger(
                project_id="p1",
                phase="RETRIEVAL",
                entry_id="e4",
                candidate_slug="demo-04-entry",
                source="injection",
                instance_id="inst-1",
                created_at="2026-12-05T00:00:00+00:00",
            )
        )

    def test_the_coverage_count_splits_null_and_non_null(self, repo) -> None:
        """MUTATION (count every row as covered): the pair differs ⇒ red."""
        self._seed(repo)
        covered, total = repo.count_ledger_instance_coverage(
            "p1",
            source="injection",
            since="2026-12-01T00:00:00+00:00",
            until="2026-12-03T00:00:00+00:00",
        )
        assert (covered, total) == (1, 2)

    def test_the_window_is_half_open(self, repo) -> None:
        """MUTATION (close the upper bound): the total differs ⇒ red.

        A row created exactly AT ``until`` is EXCLUDED: the window is
        ``[since, until)``. The fixture's fourth row sits exactly on
        the bound, so it is the row the half-open rule decides — a
        closed upper bound would count it and the total would be 3.
        """
        self._seed(repo)
        covered, total = repo.count_ledger_instance_coverage(
            "p1",
            source="injection",
            since="2026-12-01T00:00:00+00:00",
            until="2026-12-05T00:00:00+00:00",
        )
        assert (covered, total) == (1, 2)
        # One second later the bound row IS in the window — the pair
        # above is the half-open rule, not a missing row.
        wider = repo.count_ledger_instance_coverage(
            "p1",
            source="injection",
            since="2026-12-01T00:00:00+00:00",
            until="2026-12-05T00:00:01+00:00",
        )
        assert wider == (2, 3)

    def test_the_source_filter_is_applied(self, repo) -> None:
        """MUTATION (ignore the source): the total differs ⇒ red."""
        self._seed(repo)
        covered, total = repo.count_ledger_instance_coverage(
            "p1",
            source="query",
            since="2026-12-01T00:00:00+00:00",
            until="2026-12-03T00:00:00+00:00",
        )
        assert (covered, total) == (1, 1)

    def test_the_count_is_read_only(self, repo) -> None:
        """The coverage read writes NOTHING (read-only surface)."""
        self._seed(repo)
        before = len(repo.query_ledger("p1", limit=None))
        repo.count_ledger_instance_coverage(
            "p1",
            source="injection",
            since="2026-12-01T00:00:00+00:00",
            until="2026-12-03T00:00:00+00:00",
        )
        assert len(repo.query_ledger("p1", limit=None)) == before


# ── G4.12 — the counted drop ─────────────────────────────────────────


class _FailingAppendRepo:
    """A repository whose ledger append ALWAYS fails."""

    def __init__(self, inner: POKRepository) -> None:
        self._inner = inner
        self.failed_appends = 0

    def append_ledger(self, entry):  # noqa: ANN001, ANN201
        self.failed_appends += 1
        raise RuntimeError("ledger store is down")

    def __getattr__(self, name):
        return getattr(self._inner, name)


class TestCountedDrop:
    def test_a_failed_append_leaves_the_block_unchanged(self, engine) -> None:
        """G4.12 (i) — the POK block still renders, UNCHANGED.

        MUTATION (drop the entries on failure): the comparison fails ⇒ red.
        """
        healthy_repo = POKRepository(engine)
        healthy = admit_view(
            _rows(1),
            agent_id="worker",
            now=NOW,
            on_retrieval=make_retrieval_recorder(healthy_repo, "p1"),
        )
        failing_repo = _FailingAppendRepo(POKRepository(engine))
        failing = admit_view(
            _rows(1),
            agent_id="worker",
            now=NOW,
            on_retrieval=make_retrieval_recorder(failing_repo, "p1"),
        )
        assert render_pok_block(failing) == render_pok_block(healthy)
        assert render_pok_block(failing) is not None

    def test_the_query_read_is_unaffected(self, engine) -> None:
        """G4.12 (ii) — the POK READ still returns.

        The query-side recorder is a DIFFERENT population and stays
        log-only; the read itself is never blocked by a failed write.
        """
        service = POKService(engine)
        service.upsert(
            project_id="p1",
            slug="demo-01-entry",
            body="The body of the read entry.",
            audience="both",
            agent_id="developer",
        )
        service._repo = _FailingAppendRepo(service._repo)
        outcome = service.query(project_id="p1", agent_id="worker")
        assert [e.slug for e in outcome.entries] == ["demo-01-entry"]

    def test_exactly_one_counted_drop_is_recorded(self, engine) -> None:
        """G4.12 (iii) — the DELTA is exactly one for one failed append.

        MUTATION (count twice / not at all): the delta differs ⇒ red.
        """
        repo = POKRepository(engine)
        failing = _FailingAppendRepo(repo)
        before = retrieval_append_drops()
        admit_view(
            _rows(1),
            agent_id="worker",
            now=NOW,
            on_retrieval=make_retrieval_recorder(failing, "p1"),
        )
        after = retrieval_append_drops()
        assert after - before == 1
        assert failing.failed_appends == 1

    def test_no_exception_propagates_to_the_injection_caller(
        self, engine
    ) -> None:
        """G4.12 (iv) — ZERO exceptions reach the caller.

        MUTATION (let the failure escape): the assertion fails ⇒ red.
        """
        failing = _FailingAppendRepo(POKRepository(engine))
        result = admit_view(
            _rows(1),
            agent_id="worker",
            now=NOW,
            on_retrieval=make_retrieval_recorder(failing, "p1"),
        )
        assert result.degraded is False
        assert len(result.entries) == 1

    def test_the_drop_counter_is_not_reset_by_the_test_suite(self) -> None:
        """The counter is PROCESS-LOCAL and has NO reset function.

        MUTATION (add a reset): the assertion fails ⇒ red.
        """
        import daemon.services.pok_injection as injection_mod

        assert not hasattr(injection_mod, "reset_retrieval_append_drops")
        assert isinstance(retrieval_append_drops(), int)

    def test_the_append_failure_is_counted_with_its_mode(self) -> None:
        """G4.12 (iii) — the count AND the MODE.

        MUTATION (count the wrong mode): the assertion fails ⇒ red.
        """
        failing = _FailingAppendRepo(POKRepository(_mem_engine()))
        before = retrieval_append_drops()
        modes_before = len(retrieval_append_drop_modes())
        admit_view(
            _rows(1),
            agent_id="worker",
            now=NOW,
            on_retrieval=make_retrieval_recorder(failing, "p1"),
        )
        assert retrieval_append_drops() - before == 1
        modes = retrieval_append_drop_modes()[modes_before:]
        assert modes == (RETRIEVAL_APPEND_DROP_APPEND_FAILED,), modes


class TestReceiptUnbuildableContainment:
    """G4.12 (amended) — the NEW failure mode, GATED, not prose.

    A rejected-slug set that CANNOT BE BUILT OR SERIALISED yields the
    SAME containment posture: the POK block still renders, the query
    result still returns, exactly ONE counted drop (with the
    ``receipt_unbuildable`` MODE), and ZERO exceptions propagate.
    """

    def test_an_unbuildable_receipt_yields_the_same_containment_posture(
        self, engine, monkeypatch
    ) -> None:
        """MUTATION (let the build raise): the assertions fail ⇒ red."""
        import daemon.services.pok_injection as injection_mod

        class _UnbuildableReceipt:
            def __init__(self, *args, **kwargs):  # noqa: ANN002, ANN003
                raise ValueError("the slug cannot be serialised")

        monkeypatch.setattr(injection_mod, "OmissionReceipt", _UnbuildableReceipt)

        healthy = admit_view(_rows(12), agent_id="worker", now=NOW)
        healthy_block = render_pok_block(healthy)
        assert healthy_block is not None

        before = retrieval_append_drops()
        modes_before = len(retrieval_append_drop_modes())

        # (iv) ZERO exceptions propagate to the injection caller.
        result = admit_view(_rows(12), agent_id="worker", now=NOW)

        # (i) the POK block still renders, with UNCHANGED content.
        assert result.degraded is False
        assert render_pok_block(result) == healthy_block

        # (iii) exactly ONE counted drop, with the right MODE.
        assert retrieval_append_drops() - before == 1
        modes = retrieval_append_drop_modes()[modes_before:]
        assert modes == (RETRIEVAL_APPEND_DROP_RECEIPT_UNBUILDABLE,), modes

        # The exact count survives even though the receipt is empty.
        assert result.omitted == healthy.omitted
        assert result.omissions == []
        assert result.omissions_remaining == result.omitted

    def test_the_query_read_is_unaffected_by_an_unbuildable_receipt(
        self, engine, monkeypatch
    ) -> None:
        """(ii) the query result still returns.

        MUTATION (let the build reach the read): the read fails ⇒ red.
        """
        import daemon.services.pok_injection as injection_mod

        class _UnbuildableReceipt:
            def __init__(self, *args, **kwargs):  # noqa: ANN002, ANN003
                raise ValueError("the slug cannot be serialised")

        monkeypatch.setattr(injection_mod, "OmissionReceipt", _UnbuildableReceipt)

        service = POKService(engine)
        service.upsert(
            project_id="p1",
            slug="demo-01-entry",
            body="The body of the read entry.",
            audience="both",
            agent_id="developer",
        )
        outcome = service.query(project_id="p1", agent_id="worker")
        assert [e.slug for e in outcome.entries] == ["demo-01-entry"]

    def test_there_is_one_counter_population(self) -> None:
        """ONE counter, TWO modes — never two counters.

        MUTATION (mint a second counter): the assertion fails ⇒ red.
        """
        import daemon.services.pok_injection as injection_mod

        counters = [
            name
            for name in dir(injection_mod)
            if name.startswith("_retrieval_append_drop")
            and isinstance(getattr(injection_mod, name), int)
        ]
        assert counters == ["_retrieval_append_drops"], counters
        assert injection_mod.RETRIEVAL_APPEND_DROP_APPEND_FAILED != (
            injection_mod.RETRIEVAL_APPEND_DROP_RECEIPT_UNBUILDABLE
        )


# ── G4.4 — the ALTER costs no new writes (the REAL A/B) ──────────────


def _load_prechange_module(tmp_path: Path):
    """Import the PRE-CHANGE ``pok_injection`` under a distinct name.

    The bytes come from ``git show 856e9944f:<path>`` — the baseline
    commit — so the A/B compares the tree's own history, not a
    hand-written imitation of it.
    """
    source = subprocess.run(
        ["git", "show", f"{PRECHANGE_COMMIT}:{PRECHANGE_SOURCE}"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    path = tmp_path / "pok_injection_prechange.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(
        "pok_injection_prechange", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["pok_injection_prechange"] = module
    spec.loader.exec_module(module)
    return module


def test_the_alter_costs_no_new_writes(tmp_path: Path) -> None:
    """G4.4 — the ledger row count AND the commit count are IDENTICAL
    before and after the change, on the SAME fixture.

    A REAL A/B: the pre-change bytes are imported from the tree's own
    history under a distinct module name, both sides run against the
    SAME database and the SAME fixture rows, and each side carries a
    ``__file__`` proof of which copy ran.

    MUTATION (add a write to the injection path): the counts differ ⇒ red.
    """
    import daemon.services.pok_injection as current_mod

    prechange = _load_prechange_module(tmp_path)
    # The ``__file__`` proof: two DIFFERENT files ran.
    assert Path(prechange.__file__) != Path(current_mod.__file__)
    assert str(Path(prechange.__file__)).startswith(str(tmp_path))
    assert "daemon/services/pok_injection.py" in str(
        Path(current_mod.__file__).as_posix()
    )

    engine = _mem_engine()
    SQLModel.metadata.create_all(
        engine,
        tables=[
            ProjectOperatingKnowledge.__table__,
            ProjectOperatingKnowledgeEmbedding.__table__,
            POKWriteGateLedger.__table__,
        ],
    )
    commits: list[int] = []
    event.listen(engine, "commit", lambda conn: commits.append(1))

    repo = POKRepository(engine)
    fixture_rows = _rows(3)

    # ── side A: the PRE-CHANGE copy ──────────────────────────────────
    pre_recorder = prechange.make_retrieval_recorder(repo, "p1")
    prechange.admit_view(
        fixture_rows, agent_id="worker", now=NOW, on_retrieval=pre_recorder
    )
    a_rows = len(repo.query_ledger("p1", limit=None))
    a_commits = len(commits)
    assert a_rows > 0, "the fixture must have produced ledger rows"

    # Reset the store AND the commit counter for side B.
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM pok_write_gate_ledger"))
    commits.clear()

    # ── side B: the CURRENT copy ─────────────────────────────────────
    cur_recorder = current_mod.make_retrieval_recorder(repo, "p1")
    current_mod.admit_view(
        fixture_rows, agent_id="worker", now=NOW, on_retrieval=cur_recorder
    )
    b_rows = len(repo.query_ledger("p1", limit=None))
    b_commits = len(commits)

    assert b_rows == a_rows, f"row count changed: {a_rows} -> {b_rows}"
    assert b_commits == a_commits, (
        f"commit count changed: {a_commits} -> {b_commits}"
    )
