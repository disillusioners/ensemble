"""THE SUBJECT SELECTOR — canonical digests, the fixed bounds, the named unknown.

WHAT IS PROVEN HERE
-------------------

* the digest is CANONICAL — the same open-state facts always digest to the
  same FULL 64-hex, and a volatile field would change it;
* the bounds are the plan's: **N = 12** subjects per batch (top-12 by
  priority, ties by ``kind`` then ``id``) and **M = 1200** characters per
  subject (an over-M subject is TRUNCATED to its highest-priority facts and
  the truncation is recorded, and the digest is computed on the TRUNCATED
  facts so it stays stable);
* the named unknown: a capped scan or an unreadable source yields
  ``DISPOSITION_UNREADABLE(joins_or_overflow)`` — never a guessed number
  and never a minted "no change";
* there are exactly FOUR named sources — ``board-item`` / ``mission`` /
  ``anomaly`` / ``lane`` — and no fifth.
"""
from __future__ import annotations

from typing import Any

import pytest

from daemon.services.board_service import DEFAULT_LIMIT, MAX_LIMIT
from daemon.services.futurer_sweep import subjects as subjects_module
from daemon.services.futurer_sweep.subjects import (
    DISPOSITION_UNREADABLE,
    MAX_FACTS_CHARS_PER_SUBJECT,
    MAX_SUBJECTS_PER_BATCH,
    SOURCE_KINDS,
    AnomalySource,
    BoardItemSource,
    LaneSource,
    MissionSource,
    Subject,
    canonical_json,
    compute_digest,
    select_subjects,
    truncate_facts,
)


class _FakeSource:
    """A source that returns a fixed read."""

    def __init__(self, kind: str, method: str, read: Any) -> None:
        self.kind = kind
        self.method = method
        self._read = read

    def read(self) -> Any:
        return self._read()


def _read(
    kind: str = "board-item",
    method: str = "board_list_non_terminal",
    rows: list[dict[str, Any]] | None = None,
    eligible: int | None = None,
    complete: bool = True,
    error: str | None = None,
) -> Any:
    return subjects_module.SourceRead(
        method=method,
        kind=kind,
        rows=list(rows or []),
        eligible=eligible if eligible is not None else len(rows or []),
        complete=complete,
        error=error,
    )


def _row(index: int, priority: int = 1, kind: str = "board-item") -> dict[str, Any]:
    return {
        "id": "wi-%08x" % index,
        "title": "subject %d" % index,
        "priority": priority,
        "facts": {"status": "todo", "priority": priority, "tags": ["b", "a"]},
    }


# ── the digest ─────────────────────────────────────────────────────────────


def test_the_digest_is_canonical_and_stable() -> None:
    """The same facts always digest to the same FULL 64-hex."""
    facts = {"status": "todo", "priority": 3, "tags": ["b", "a"]}
    first = compute_digest(facts)
    second = compute_digest({"tags": ["a", "b"], "priority": 3, "status": "todo"})
    assert first == second, "the canonical form must not depend on insertion order"
    assert len(first) == 64
    assert first == first.lower()
    assert all(char in "0123456789abcdef" for char in first)


def test_a_volatile_field_changes_the_digest() -> None:
    """A volatile field MUST change the digest — that is why there are none."""
    base = {"status": "todo"}
    assert compute_digest(base) != compute_digest({**base, "updated_at": "2026-12-24"})


def test_the_canonical_json_sorts_lists_and_keys() -> None:
    """The canonical form sorts both the keys and the lists."""
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    assert canonical_json({"tags": ["c", "a", "b"]}) == '{"tags":["a","b","c"]}'


# ── the bounds ─────────────────────────────────────────────────────────────


def test_n_is_twelve_subjects_per_batch() -> None:
    """N = 12 — the top 12 by priority, ties broken by kind then id."""
    assert MAX_SUBJECTS_PER_BATCH == 12
    rows = [_row(index, priority=index % 5) for index in range(40)]
    result = select_subjects([_FakeSource("board-item", "board_list_non_terminal", lambda: _read(rows=rows))])
    assert len(result.subjects) == 12


def test_the_selection_is_deterministic_on_ties() -> None:
    """Ties break by ``kind`` then ``id`` — the order never wobbles."""
    rows = [_row(index, priority=3) for index in range(20)]
    first = select_subjects(
        [_FakeSource("board-item", "board_list_non_terminal", lambda: _read(rows=rows))]
    )
    second = select_subjects(
        [_FakeSource("board-item", "board_list_non_terminal", lambda: _read(rows=rows))]
    )
    assert [s.id for s in first.subjects] == [s.id for s in second.subjects]
    assert [s.id for s in first.subjects] == sorted(s.id for s in first.subjects)


def test_m_is_1200_chars_per_subject_and_the_truncation_is_recorded() -> None:
    """M = 1200 — an over-M subject is TRUNCATED and says so."""
    assert MAX_FACTS_CHARS_PER_SUBJECT == 1200
    big = {"status": "todo", "priority": 3, "title": "x" * 2000, "tags": ["a"]}
    truncated = truncate_facts(big, "board-item")
    assert truncated["truncated"] is True
    assert len(canonical_json(truncated)) <= MAX_FACTS_CHARS_PER_SUBJECT
    # The digest is computed on the TRUNCATED facts — so it stays stable.
    digest = compute_digest(truncated)
    assert digest == compute_digest(truncate_facts(big, "board-item"))


def test_a_subject_under_the_budget_is_not_truncated() -> None:
    """A subject under M carries no truncation marker."""
    small = {"status": "todo", "priority": 1}
    truncated = truncate_facts(small, "board-item")
    assert "truncated" not in truncated


# ── the named unknown ──────────────────────────────────────────────────────


def test_a_capped_scan_yields_the_named_unknown() -> None:
    """A capped scan ⇒ ``DISPOSITION_UNREADABLE(joins_or_overflow)``.

    The board list caps at 200 with NO offset, so a capped board scan IS
    an incomplete scan — the denominator is unknown and is NOT guessed.
    """
    result = select_subjects(
        [
            _FakeSource(
                "board-item",
                "board_list_non_terminal",
                lambda: _read(rows=[_row(1)], eligible=None, complete=False),
            )
        ]
    )
    assert result.disposition == DISPOSITION_UNREADABLE
    assert result.unreadable is True
    assert result.subjects == [], "a capped scan contributes no subjects"


def test_a_failed_read_yields_the_named_unknown_and_never_a_guess() -> None:
    """A raised read ⇒ the named unknown — never a minted "no change"."""

    class _Exploding:
        kind = "mission"
        method = "job_queue_open_missions"

        def read(self) -> Any:
            raise RuntimeError("the mission table is unreadable")

    result = select_subjects([_Exploding()])
    assert result.disposition == DISPOSITION_UNREADABLE
    assert result.subjects == []
    assert result.census[0].eligible is None
    assert "RuntimeError" in (result.census[0].error or "")


def test_the_coverage_of_an_unknown_denominator_is_never_a_number() -> None:
    """The coverage of an unknown denominator is the named unknown."""
    assert subjects_module.coverage_string(3, None) is None
    assert subjects_module.coverage_string(3, 0) is None
    assert subjects_module.coverage_string(3, 4) == "0.75"


# ── the four named sources ─────────────────────────────────────────────────


def test_there_are_exactly_four_named_sources() -> None:
    """``board-item`` / ``mission`` / ``anomaly`` / ``lane`` — and no fifth."""
    assert SOURCE_KINDS == ("board-item", "mission", "anomaly", "lane")
    assert "open-question" not in SOURCE_KINDS, (
        "open-question is DEFERRED — it has no confirmed daemon-side source"
    )
    assert set(subjects_module.KIND_CODES) == set(SOURCE_KINDS)
    assert set(subjects_module.METHODS) == {
        "board_list_non_terminal",
        "job_queue_open_missions",
        "anomaly_open_reports",
        "shared_meta_active_lanes",
        "selected_subjects_over_eligible",
        "consults_enqueued_in_batch",
        "consults_landed_in_batch",
        "provider_failures_in_batch",
    }


def test_the_board_source_reads_the_non_terminal_items(board_service: Any) -> None:
    """The board source reads ``todo|in_progress|blocked`` — and not ``done``."""
    board_service.create_item(title="open one", created_by_instance="daemon:test")
    blocked = board_service.create_item(title="blocked one", created_by_instance="daemon:test")
    board_service.update_item(
        item_id=blocked["id"], status="blocked", author_instance="daemon:test"
    )
    done = board_service.create_item(title="finished", created_by_instance="daemon:test")
    board_service.update_item(item_id=done["id"], status="done", author_instance="daemon:test")

    source = BoardItemSource(board_service)
    read = source.read()
    assert read.method == "board_list_non_terminal"
    assert read.complete is True
    assert read.eligible == 2
    statuses = sorted(row["facts"]["status"] for row in read.rows)
    assert statuses == ["blocked", "todo"]


def test_the_board_source_reports_a_capped_scan(board_service: Any) -> None:
    """A board page that reports ``has_more`` is an INCOMPLETE scan."""

    class _CappedBoard:
        def list_items(self, **kwargs: Any) -> dict[str, Any]:
            return {
                "items": [{"id": "wi-1", "title": "t", "status": "todo", "priority": 1, "tags": []}],
                "count": 1,
                "has_more": True,
                "applied_limit": 200,
            }

    read = BoardItemSource(_CappedBoard()).read()
    assert read.complete is False
    assert read.eligible is None
    assert read.unreadable is True


def test_the_lane_source_reads_the_active_lane_registry() -> None:
    """The lane source reads the ``wt.active.*`` records with ``state=active``."""
    records = {
        "wt.active.feature/x.wi-1": {"state": "active", "slug": "feature/x", "task_id": "wi-1"},
        "wt.claim.feature/x.wi-1": {"state": "claimed", "slug": "feature/x", "task_id": "wi-1"},
        "wt.active.feature/y.wi-2": {"state": "active", "slug": "feature/y", "task_id": "wi-2"},
        "other.key": {"state": "active", "slug": "nope"},
    }
    read = LaneSource(lambda: records).read()
    assert read.method == "shared_meta_active_lanes"
    assert read.eligible == 2
    assert sorted(row["id"] for row in read.rows) == [
        "wt.active.feature/x.wi-1",
        "wt.active.feature/y.wi-2",
    ]
    # The facts carry NO absolute host path and NO volatile field.
    for row in read.rows:
        assert set(row["facts"]) == {"state", "slug", "task_id"}


def test_the_mission_and_anomaly_sources_shape_their_rows() -> None:
    """The mission and anomaly sources shape their rows into facts."""
    mission = MissionSource(
        lambda: [
            {
                "id": "job-1",
                "title": "a mission",
                "agent_id": "futurer",
                "job_type": "task",
                "admission_state": "queued",
                "task_status": "running",
                "task_type": "process_message",
                "priority": 3,
            }
        ]
    ).read()
    assert mission.method == "job_queue_open_missions"
    assert mission.rows[0]["facts"]["admission_state"] == "queued"
    assert mission.rows[0]["facts"]["task_status"] == "running"

    anomaly = AnomalySource(
        lambda: [
            {
                "id": "cluster-1",
                "title": "an anomaly",
                "category": "tool-failure",
                "severity": "major",
                "max_severity": "major",
                "report_count": 2,
                "outcome": "accepted",
                "agent_id": "worker",
                "priority": 0,
            }
        ]
    ).read()
    assert anomaly.method == "anomaly_open_reports"
    assert anomaly.rows[0]["facts"]["severity"] == "major"
    assert anomaly.rows[0]["facts"]["report_count"] == 2


def test_the_default_mission_reader_reads_the_job_queue(
    sweep_engine: Any,
) -> None:
    """The default mission reader reads the open job-queue rows."""
    from sqlmodel import Session

    from daemon.repositories.job_queue.models import AdmissionState, JobItem

    with Session(sweep_engine) as session:
        session.add(
            JobItem(
                agent_id="futurer",
                agent_dir="agents/futurer",
                message="m",
                project_id="proj",
                admission_state=AdmissionState.QUEUED.value,
                job_type="task",
            )
        )
        session.add(
            JobItem(
                agent_id="worker",
                agent_dir="agents/worker",
                message="m",
                project_id="proj",
                admission_state=AdmissionState.DONE.value,
                job_type="task",
            )
        )
        session.commit()

    rows = subjects_module.default_mission_reader(sweep_engine)()
    assert [row["admission_state"] for row in rows] == ["queued"]
    assert rows[0]["agent_id"] == "futurer"


def test_the_subject_shape_matches_the_plan() -> None:
    """The subject's shape is exactly plan §5.2."""
    subject = Subject(
        kind="board-item",
        id="wi-edee77a7",
        title="the reconciliation",
        facts={"status": "todo"},
        digest="a" * 64,
        priority=3,
        readers=("board_list",),
    )
    assert subject.kind in SOURCE_KINDS
    assert subject.key() == "board-item|wi-edee77a7"
    assert len(subject.digest) == 64
    assert subject.readers == ("board_list",)


@pytest.mark.parametrize("kind", SOURCE_KINDS)
def test_every_kind_has_a_fact_priority_order(kind: str) -> None:
    """Every kind declares which facts survive the truncation."""
    assert kind in subjects_module.FACT_PRIORITY
    assert subjects_module.FACT_PRIORITY[kind]


# ── the SCOPE-CAPABILITY PROBE ───────────────────────────────────────────
#
# The board read may be BOUND to a scope.  A scope that holds NO row of
# ANY status cannot hold an OPEN row either, so its zero is NOT a quiet
# hour — the denominator is UNKNOWN, the read is UNREADABLE, and the
# selection must carry the named unknown instead of a fabricated "nothing
# to do".
#
# The discriminator is rows of ANY status — a scope that holds a ``done``
# item but no open one is GENUINELY quiet (the pin below).


class FakeBoardService:
    """A stand-in for :class:`BoardService` honouring the list contract.

    The contract is mirrored from ``daemon/services/board_service.py``
    (``list_items`` at ``:314-426``): the filters are keyword-only, the
    status filter expands ``"open"`` to the three non-terminal statuses
    and any OTHER status is an equality, a FALSY ``project_id`` means NO
    filter while a TRUTHY one is a STRICT equality, the limit is clamped
    to 1..200 and ``has_more`` is the ``+1`` probe over the FILTERED set
    (the same shape the real service returns).

    Every call is recorded in :attr:`calls` — a test can then assert that
    a read was UNBOUND (``project_id is None``).
    """

    def __init__(self, items: list[dict[str, Any]] | None = None) -> None:
        self.items = [dict(item) for item in (items or [])]
        #: Every call, in order.
        self.calls: list[dict[str, Any]] = []

    def list_items(
        self,
        *,
        status: str | None = None,
        project_id: str | None = None,
        tag: str | None = None,
        due_before: str | None = None,
        limit: int = DEFAULT_LIMIT,
        with_notes: bool = False,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "status": status,
                "project_id": project_id,
                "tag": tag,
                "due_before": due_before,
                "limit": limit,
                "with_notes": with_notes,
            }
        )
        rows = list(self.items)
        if status is not None:
            if status == "open":
                rows = [
                    row
                    for row in rows
                    if row.get("status") in subjects_module.BOARD_OPEN_STATUSES
                ]
            else:
                rows = [row for row in rows if row.get("status") == status]
        if project_id:
            rows = [row for row in rows if row.get("project_id") == project_id]
        bounded = max(1, min(int(limit), MAX_LIMIT))
        has_more = len(rows) > bounded
        page = rows[:bounded]
        return {
            "items": [dict(row) for row in page],
            "count": len(page),
            "has_more": has_more,
            "applied_limit": bounded,
        }


def _board_item(
    item_id: str,
    *,
    status: str = "todo",
    project_id: str | None = None,
    priority: int = 1,
) -> dict[str, Any]:
    """One board row in the canonical item shape."""
    return {
        "id": item_id,
        "title": item_id,
        "status": status,
        "priority": priority,
        "project_id": project_id,
        "tags": [],
    }


def test_a_scope_that_cannot_hold_rows_is_unreadable_not_quiet() -> None:
    """A bound scope holding NO row of ANY status ⇒ UNREADABLE, never quiet.

    The whole board elsewhere is NON-empty — only the BOUND scope is
    empty.  The scope-capability probe must catch that: the denominator
    is UNKNOWN, the read is unreadable, and the selection carries the
    named unknown instead of a fabricated quiet hour.
    """
    board = FakeBoardService(
        [
            _board_item("wi-elsewhere", status="todo", project_id="scope-other"),
            _board_item("wi-elsewhere-done", status="done", project_id="scope-other"),
        ]
    )
    source = BoardItemSource(board, project_id="scope-x")

    read = source.read()
    assert read.complete is False, (
        "a scope that holds NO row of any status cannot be a COMPLETE read"
    )
    assert read.eligible is None, (
        "the denominator of a scope that cannot hold a row is UNKNOWN"
    )
    assert read.error, "an unreadable scope carries a TYPED error"
    assert "scope" in (read.error or "").lower(), (
        "the scope error must name the scope it could not read"
    )
    assert read.unreadable is True

    result = select_subjects([source])
    assert result.disposition is not None, (
        "an unreadable source forces a named disposition"
    )
    assert result.subjects == [], "an unreadable source contributes no subjects"

    # The named constant the fix defines — asserted by EXISTENCE, never by
    # its literal (the literal is not load-bearing for the contract).
    assert getattr(subjects_module, "BOARD_SCOPE_EMPTY", None) is not None, (
        "the scope error must be a NAMED constant on the subjects module"
    )


def test_a_scope_that_holds_rows_but_none_open_is_genuinely_quiet() -> None:
    """A bound scope WITH rows but NO open item ⇒ a genuine quiet hour.

    This node keeps A1 honest: the probe discriminates on rows of ANY
    status, so a scope that CAN hold rows reports ``complete=True`` and
    ``eligible=0`` — NOT a named unknown.
    """
    board = FakeBoardService(
        [_board_item("wi-done", status="done", project_id="scope-quiet")]
    )
    source = BoardItemSource(board, project_id="scope-quiet")

    read = source.read()
    assert read.complete is True, "a scope that holds rows is a COMPLETE read"
    assert read.eligible == 0, "no open item in scope ⇒ zero ELIGIBLE"
    assert read.error is None, "a genuinely quiet scope carries NO error"
    assert read.unreadable is False

    result = select_subjects([source])
    assert result.disposition is None, (
        "a genuinely quiet scope is NOT a named unknown"
    )
    assert result.subjects == []


def test_a_capped_scope_read_is_unreadable_and_names_the_cap() -> None:
    """More than 200 open items in scope ⇒ a CAPPED (incomplete) read.

    The board list caps at 200 with NO offset, so a capped page IS an
    incomplete scan — the denominator is unknown and the cap is named.
    """
    board = FakeBoardService(
        [
            _board_item("wi-%04d" % index, status="todo", project_id="scope-big")
            for index in range(201)
        ]
    )
    read = BoardItemSource(board, project_id="scope-big").read()
    assert read.complete is False
    assert read.eligible is None
    assert read.unreadable is True
    assert "board list capped at 200" in (read.error or ""), (
        "the capped read must name the 200 cap"
    )


def test_an_empty_census_is_a_named_disposition_not_a_quiet_hour() -> None:
    """A selection that read NOTHING is not a quiet hour.

    ``select_subjects([])`` — no source at all — must carry a named
    disposition.  A tick that read nothing has an UNKNOWN denominator,
    and "nothing was read" is not "there was nothing to do".
    """
    result = select_subjects([])
    assert result.subjects == []
    assert result.disposition is not None, (
        "an empty census must carry a NAMED disposition, not a quiet hour"
    )
    assert isinstance(result.disposition, str)
    assert result.disposition.strip(), "the named disposition is not empty"


# ── the probe's own failure ────────────────────────────────────────────────


class _ProbeRaisingBoard(FakeBoardService):
    """A board that raises ONLY on the scope-capability probe call (status=None)."""

    def list_items(self, *, status=None, **kwargs):
        if status is None:
            raise RuntimeError("probe query blew up")
        return super().list_items(status=status, **kwargs)


def test_a_failing_probe_is_unreadable_and_names_the_probe() -> None:
    """A probe that RAISES leaves the read UNREADABLE — and the error names the probe.

    The main ``status="open"`` read succeeds; only the ``status=None``
    probe query blows up.  The denominator is UNKNOWN either way — the
    read must be UNREADABLE (never a guessed eligible count) and the
    error must NAME the probe so the tick's detail points at the probe,
    not at an ambiguous board failure.
    """
    board = _ProbeRaisingBoard(
        [_board_item("wi-other", status="todo", project_id="scope-other")]
    )
    source = BoardItemSource(board, project_id="scope-x")
    read = source.read()
    assert read.unreadable is True, (
        "a probe that raised leaves the denominator UNKNOWN"
    )
    assert read.complete is False, "a failed probe is not a COMPLETE read"
    assert read.eligible is None, "the denominator of a failed probe is UNKNOWN"
    assert "probe" in (read.error or "").lower(), (
        "the error must NAME the probe: %r" % (read.error,)
    )
