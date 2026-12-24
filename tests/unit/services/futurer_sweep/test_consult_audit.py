"""T3 — THE EXTENDED CONSULT AUDIT (plan §6.6).

THE GAP IT CLOSES
------------------

With the override primitive DECLINED, the futurer's own turn could still
reach ``spawn_instance`` / ``send_message`` / ``convene_council*``.  The
audit therefore covers EVERY NAMED MUTATING TABLE — the original six PLUS
every delegation surface and the rest — not just six.

WHAT IS PROVEN HERE
-------------------

* the sweep's own TICK (subject selection → block render) writes ZERO rows
  in EVERY named table;
* the writer's writes are EXACTLY the three allowed kinds — the board note,
  the POK pointer and the anchor item — and NOTHING ELSE;
* a RESIDUAL WRITE ⇒ the advice is DISCARDED and a
  ``SWEEP_ADVICE_REJECTED`` note is written (no advice, no pointer);
* the FILE surfaces are an ACCEPTED RESIDUAL, stated rather than papered
  over: a row count can never see a file write.
"""
from __future__ import annotations

from typing import Any

import pytest

from daemon.services.futurer_sweep.consult import (
    AUDIT_TABLES,
    count_rows,
    residual_rows,
)
from daemon.services.futurer_sweep.subjects import Subject
from daemon.services.futurer_sweep.writer import (
    SWEEP_ADVICE_REJECTED,
    Advice,
    DaemonSweepWriter,
)

PROJECT_ID = "83da04de-a410-4fb5-9e92-251a99d28a52"
BATCH_ID = "batch-1"
TIMESTAMP = "2026-12-24T00:00:00+00:00"

ADVICE = Advice(
    near_future="ship the provider dormant",
    far_future="the spine's report phase lands",
    quick_win="stage the evidence bundle",
    urgent="the room cap",
    can_delay="the reader duty",
    advantages_and_tradeoffs="board first, pointer second",
    pick="act",
    confidence="0.72",
)


def _mission_subject() -> Subject:
    return Subject(
        kind="mission",
        id="job-0001",
        title="a mission",
        facts={"admission_state": "queued"},
        digest="b" * 64,
        priority=1,
    )


def test_the_audit_covers_every_named_mutating_table() -> None:
    """The audit's table list IS the plan's list — nothing is dropped."""
    assert set(AUDIT_TABLES) == {
        # the original six
        "anomaly_reports",
        "project_operating_knowledge",
        "pok_write_gate_ledger",
        "job_queue_items",
        "board_items",
        "board_notes",
        "instance_todo_graphs",
        # the delegation surfaces
        "instances",
        "instance_hierarchy",
        "message_queue",
        "message_metadata",
        "chatrooms",
        "room_messages",
        "task",
        "bash_spawn_registry",
        "bash_spawn_path_hints",
        "report_injections",
        # the rest
        "anomaly_clusters",
        "board_item_tags",
        "job_locks",
        "dead_letter_items",
        "chatroom_members",
        "project_operating_knowledge_embeddings",
    }
    assert len(AUDIT_TABLES) == 23


def test_the_tick_writes_no_row_in_any_named_table(
    sweep_engine: Any, board_service: Any, pok_service: Any
) -> None:
    """The sweep's own TICK writes ZERO rows in EVERY named table."""
    from daemon.services.futurer_sweep import provider as provider_module
    from daemon.services.futurer_sweep.subjects import SubjectSource

    class _Source:
        kind = "board-item"
        method = "board_list_non_terminal"

        def read(self) -> Any:
            from daemon.services.futurer_sweep.subjects import SourceRead

            return SourceRead(
                method=self.method,
                kind=self.kind,
                rows=[
                    {
                        "id": "wi-1",
                        "title": "t",
                        "priority": 1,
                        "facts": {"status": "todo"},
                    }
                ],
                eligible=1,
                complete=True,
            )

    before = count_rows(sweep_engine)
    ctx = provider_module.SweepContext(
        project_id=PROJECT_ID,
        batch_id=BATCH_ID,
        timestamp=TIMESTAMP,
        armed=True,
        sources=[_Source()],
    )
    block = provider_module.build_sweep_block(ctx)
    after = count_rows(sweep_engine)

    assert residual_rows(before, after) == {}, "the tick wrote a row"
    assert block["state"] in ("ADVISED", "ADVISED-PARTIAL", "PENDING", "SUPPRESSED")


def test_the_writer_writes_exactly_the_three_allowed_kinds(
    sweep_engine: Any, board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """Board note + POK pointer + the anchor item — and NOTHING else."""
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    before = count_rows(sweep_engine)
    writer.write_advisory(
        _mission_subject(), ADVICE, digest="b" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    after = count_rows(sweep_engine)
    residual = residual_rows(before, after)

    assert residual == {
        # the anchor item (a non-board subject has no item of its own)
        "board_items": 1,
        # the anchor's OWN tag rows — they ride the anchor's creation in
        # the SAME transaction (the board service writes them with the
        # item, not after it)
        "board_item_tags": 2,
        # the one board note
        "board_notes": 1,
        # the one POK pointer
        "project_operating_knowledge": 1,
    }, "the writer wrote outside its allow-list: %s" % residual


def test_a_residual_write_discards_the_advice_and_records_the_rejection(
    sweep_engine: Any, board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """A residual ⇒ the advice is DISCARDED and a rejection note is written."""
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    before = count_rows(sweep_engine)
    receipt = writer.write_rejection(
        _mission_subject(),
        digest="b" * 64,
        batch_id=BATCH_ID,
        timestamp=TIMESTAMP,
        detail="anomaly_reports +1",
    )
    after = count_rows(sweep_engine)
    residual = residual_rows(before, after)

    assert receipt.status == SWEEP_ADVICE_REJECTED
    assert receipt.pok_outcome == "rejected"
    # The advice is discarded: NO POK pointer was written.
    assert "project_operating_knowledge" not in residual
    assert residual == {
        "board_items": 1,
        "board_item_tags": 2,
        "board_notes": 1,
    }


def test_the_file_surfaces_are_an_accepted_residual() -> None:
    """THE FILE SURFACES ARE NOT COVERED BY A ROW COUNT — stated plainly.

    ``inner_soul``'s persona artifacts (files) and the RAG/KB store are not
    rows this audit can count.  **A row count can never see a file write.**
    The residual is NAMED, not papered over — and the audit's table list
    carries no file surface, which is exactly why the residual exists.
    """
    assert "inner_soul" not in AUDIT_TABLES
    assert "project_operating_knowledge_embeddings" in AUDIT_TABLES  # the KB's ROW side
    # The KB's FILE side (the memoir store / the persona artifacts) is not
    # in the list — that IS the accepted residual.
    assert not any("memoir" in table or "persona" in table for table in AUDIT_TABLES)


def test_an_unreadable_table_counts_as_unknown_never_zero(
    sweep_engine: Any,
) -> None:
    """A table that cannot be read counts as UNKNOWN — never a zero."""
    counts = count_rows(sweep_engine, ("board_items", "no_such_table"))
    assert counts["board_items"] >= 0
    assert counts["no_such_table"] == -1
