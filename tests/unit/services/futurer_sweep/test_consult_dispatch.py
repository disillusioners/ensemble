"""Consult dispatch smoke tests (re-derived)."""
from __future__ import annotations

import pytest

from daemon.services.futurer_sweep.consult import ConsultDispatcher, CONSULT_QUEUE_MISSING
from daemon.services.futurer_sweep.subjects import Subject


def _subject(index: int = 1) -> Subject:
    return Subject(
        kind="board-item",
        id="wi-%08x" % index,
        title="subject %d" % index,
        facts={"status": "todo"},
        digest="%064x" % index,
        priority=3,
    )


class _FakeJobs:
    def __init__(self):
        class _Repo:
            def get_by_name(self, project_id, name):
                return None
        self._queue_repo = _Repo()


@pytest.mark.asyncio
async def test_dispatcher_enqueue_missing_queue_returns_typed_outcome():
    jobs = _FakeJobs()
    # v0.33.8 (G2): the dispatcher no longer takes ``staged_root`` — the
    # evidence bundle rides the consult JOB ROW's metadata; there is no
    # staged root and no file.
    dispatcher = ConsultDispatcher(jobs, project_id="p1")
    outcome = await dispatcher.enqueue([_subject()], batch_id="b1", timestamp="2026-01-01T00:00:00+00:00")
    assert getattr(outcome, "status", None) == CONSULT_QUEUE_MISSING
