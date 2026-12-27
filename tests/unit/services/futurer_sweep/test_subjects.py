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
