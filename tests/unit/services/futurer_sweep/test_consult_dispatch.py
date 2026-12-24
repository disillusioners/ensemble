"""THE CONSULT DISPATCH PATH — the REAL dispatcher, never a fake's method.

WHY THIS FILE EXISTS
---------------------
The provider used to call ``ctx.consult_dispatcher.enqueue_nowait(...)``
while the PRODUCTION ``ConsultDispatcher`` had NO such method: the name
existed only in two test fakes.  In production the call raised
``AttributeError``, the raise was swallowed as "CONSULT_DISPATCH_FAILED",
and the consult was NEVER enqueued — while every test stayed green
against the fake.  The dispatch path was DEAD.

WHAT IS PROVEN HERE
-------------------
* the method the provider calls EXISTS on the REAL ``ConsultDispatcher``
  (the pin is against the production class, never a fake);
* the provider drives the REAL dispatcher class end to end — a fake that
  implements a method the production class lacks can no longer make the
  suite green;
* the dispatch NEVER blocks the tick: the tick returns while the enqueue
  is still in flight;
* a dispatch that genuinely CANNOT happen (no queue, no staged root, a
  missing method) is a NAMED, COUNTED failure — the block never claims
  "advice is pending" when nothing was dispatched;
* an UNREADABLE queue is the NAMED UNKNOWN, never a zeroed counter.
"""
from __future__ import annotations

import time
from typing import Any

from daemon.services.futurer_sweep.consult import (
    CONSULT_BUNDLE_UNSTAGED,
    CONSULT_DISPATCH_SCHEDULED,
    CONSULT_QUEUE_MISSING,
    CONSULT_QUEUE_UNREADABLE,
    ConsultDispatcher,
    read_batch_consults,
)
from daemon.services.futurer_sweep.provider import (
    DISPATCH_METHOD,
    SweepContext,
    build_sweep_block,
)
from daemon.services.futurer_sweep.subjects import Subject

PROJECT_ID = "83da04de-a410-4fb5-9e92-251a99d28a52"
TIMESTAMP = "2026-12-24T00:00:00+00:00"


def _subject(index: int = 1) -> Subject:
    return Subject(
        kind="board-item",
        id="wi-%08x" % index,
        title="subject %d" % index,
        facts={"status": "todo"},
        digest="%064x" % index,
        priority=3,
    )


class _Queue:
    """The queue row the dispatcher resolves."""

    queue_id = "queue-1"


class _QueueRepo:
    """A queue repository that answers — or fails — the way the DB does."""

    def __init__(self, queue: Any = None, error: BaseException | None = None) -> None:
        self._queue = queue if queue is not None else _Queue()
        self._error = error
        self.calls: list[tuple[Any, ...]] = []

    def get_by_name(self, project_id: str, name: str) -> Any:
        self.calls.append((project_id, name))
        if self._error is not None:
            raise self._error
        return self._queue


class _Jobs:
    """A job-queue service stand-in — the REAL dispatcher's collaborator."""

    def __init__(
        self,
        repo: _QueueRepo,
        *,
        delay: float = 0.0,
        error: BaseException | None = None,
    ) -> None:
        self._queue_repo = repo
        self._delay = delay
        self._error = error
        self.enqueued: list[dict[str, Any]] = []

    async def enqueue(self, **kwargs: Any) -> Any:
        if self._delay:
            time.sleep(self._delay)
        if self._error is not None:
            raise self._error
        self.enqueued.append(kwargs)

        class _Job:
            job_id = "job-1"

        return _Job()


class _PendingReader:
    """A state reader that reports every subject as PENDING."""

    def read(self, subjects: Any, *, batch_id: str) -> list[Any]:
        from daemon.services.futurer_sweep import provider as provider_module

        return [
            provider_module.SubjectOutcome(subject=subject, pending=True)
            for subject in subjects
        ]


def _wait_for(predicate: Any, timeout: float = 5.0) -> bool:
    """Wait (bounded) for a predicate to become true."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


# ── the pin: the method EXISTS on the production class ─────────────────────


def test_the_dispatch_method_the_provider_calls_exists_on_the_real_class() -> None:
    """THE PIN — the provider's method is a REAL dispatcher method.

    Mutation-meaningful: rename or remove ``ConsultDispatcher.enqueue_nowait``
    and this test goes RED (the provider would then call a method that only
    a fake has — the exact defect this lane fixes).
    """
    assert DISPATCH_METHOD == "enqueue_nowait"
    assert hasattr(ConsultDispatcher, DISPATCH_METHOD), (
        "the provider calls %r, which the PRODUCTION dispatcher does not have"
        % DISPATCH_METHOD
    )
    assert callable(getattr(ConsultDispatcher, DISPATCH_METHOD))


def test_the_provider_drives_the_real_dispatcher_class(tmp_path: Any) -> None:
    """The provider + the REAL dispatcher: no dispatch failure, ever.

    Mutation-meaningful: remove the method from the REAL class and the
    provider's call raises ``AttributeError`` — the block then records
    ``CONSULT_DISPATCH_FAILED`` and this test goes RED.
    """
    jobs = _Jobs(_QueueRepo())
    dispatcher = ConsultDispatcher(
        jobs, project_id=PROJECT_ID, staged_root=str(tmp_path)
    )
    ctx = SweepContext(
        project_id=PROJECT_ID,
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1)],
        state_reader=_PendingReader(),
        consult_dispatcher=dispatcher,
    )
    block = build_sweep_block(ctx)

    assert "failures" not in block, (
        "the REAL dispatcher must dispatch cleanly: %s" % block.get("failures")
    )
    assert block["consult_dispatch_status"] == CONSULT_DISPATCH_SCHEDULED
    assert block["state"] == "PENDING", (
        "a handed-off consult leaves the advice PENDING — the block must not "
        "claim 'no change'"
    )
    # The hand-off really reaches the queue (the row is written after the
    # block was rendered).
    assert _wait_for(lambda: bool(jobs.enqueued)), "the consult was never enqueued"
    assert jobs.enqueued[0]["agent_id"] == "futurer"
    assert jobs.enqueued[0]["agent_tag"] == "consult"


def test_the_dispatch_never_blocks_the_tick(tmp_path: Any) -> None:
    """The tick returns while the enqueue is still in flight.

    Mutation-meaningful: make the dispatch WAIT for the enqueue (the old
    blocking bridge) and this test goes RED on the elapsed bound.
    """
    jobs = _Jobs(_QueueRepo(), delay=2.0)
    dispatcher = ConsultDispatcher(
        jobs, project_id=PROJECT_ID, staged_root=str(tmp_path)
    )
    ctx = SweepContext(
        project_id=PROJECT_ID,
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1)],
        state_reader=_PendingReader(),
        consult_dispatcher=dispatcher,
    )
    started = time.monotonic()
    block = build_sweep_block(ctx)
    elapsed = time.monotonic() - started
    assert elapsed < 1.0, "the dispatch blocked the tick for %.2fs" % elapsed
    assert block["consult_dispatch_status"] == CONSULT_DISPATCH_SCHEDULED


# ── a dispatch that CANNOT happen is a NAMED, COUNTED failure ──────────────


def test_a_missing_queue_is_a_named_failure_not_a_silent_zero(tmp_path: Any) -> None:
    """No queue ⇒ the block names it and claims NOTHING is pending.

    Mutation-meaningful: swallow the failure (the old behaviour) and the
    block would carry no failure and no named status — this test goes RED.
    """
    jobs = _Jobs(_QueueRepo(error=RuntimeError("the queue table is gone")))
    dispatcher = ConsultDispatcher(
        jobs, project_id=PROJECT_ID, staged_root=str(tmp_path)
    )
    ctx = SweepContext(
        project_id=PROJECT_ID,
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1)],
        state_reader=_PendingReader(),
        consult_dispatcher=dispatcher,
    )
    block = build_sweep_block(ctx)

    assert block["state"] == "UNAVAILABLE", (
        "a dispatch that never happened must not render PENDING — nothing is "
        "in flight"
    )
    failures = block.get("failures") or []
    assert any(CONSULT_QUEUE_MISSING in failure for failure in failures), failures
    # The counters render IN PLACE as UNMEASURABLE — the failure is never
    # counted as a zero.
    assert block["provider_failure_count"]["value"].startswith("UNMEASURABLE(")


def test_no_staged_root_is_a_named_refusal(tmp_path: Any) -> None:
    """No staged root ⇒ the bundle refusal is named, not swallowed."""
    jobs = _Jobs(_QueueRepo())
    dispatcher = ConsultDispatcher(jobs, project_id=PROJECT_ID, staged_root=None)
    outcome = dispatcher.enqueue_nowait(
        [_subject(1)], batch_id="b1", timestamp=TIMESTAMP
    )
    assert outcome.enqueued is False
    assert outcome.scheduled is False
    assert outcome.status == CONSULT_BUNDLE_UNSTAGED


def test_a_dispatcher_without_the_entry_point_is_a_named_failure() -> None:
    """A dispatcher that lacks the method ⇒ a NAMED failure, not a zero.

    Mutation-meaningful: drop the ``CONSULT_DISPATCH_METHOD_MISSING``
    branch and the block would carry no failure at all — this test goes RED.
    """

    class _UnwiredDispatcher:
        """A dispatcher that was never wired to the sync entry point."""

    ctx = SweepContext(
        project_id=PROJECT_ID,
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1)],
        state_reader=_PendingReader(),
        consult_dispatcher=_UnwiredDispatcher(),
    )
    block = build_sweep_block(ctx)
    failures = block.get("failures") or []
    assert any("CONSULT_DISPATCH_METHOD_MISSING" in failure for failure in failures), (
        failures
    )
    assert block["state"] == "UNAVAILABLE"


def test_a_raising_dispatcher_never_raises_out_of_the_provider() -> None:
    """A dispatch that RAISES is caught and named — the provider never raises.

    Mutation-meaningful: drop the ``except`` around the dispatch call and
    the exception escapes ``build_sweep_block`` — this test goes RED.
    """

    class _RaisingDispatcher:
        def enqueue_nowait(self, subjects: Any, *, batch_id: str, timestamp: str) -> Any:
            raise RuntimeError("the dispatch exploded")

    ctx = SweepContext(
        project_id=PROJECT_ID,
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1)],
        state_reader=_PendingReader(),
        consult_dispatcher=_RaisingDispatcher(),
    )
    block = build_sweep_block(ctx)
    assert isinstance(block, dict), "the provider returns a MAPPING, never a bare string"
    failures = block.get("failures") or []
    assert any("CONSULT_DISPATCH_FAILED" in failure for failure in failures), failures


def test_a_background_failure_is_surfaced_by_the_next_tick(tmp_path: Any) -> None:
    """A hand-off that fails AFTER the block is rendered is not swallowed.

    Mutation-meaningful: drop the ``last_dispatch_error`` read and the
    failure is invisible forever — this test goes RED.
    """
    jobs = _Jobs(_QueueRepo(), error=RuntimeError("the queue write failed"))
    dispatcher = ConsultDispatcher(
        jobs, project_id=PROJECT_ID, staged_root=str(tmp_path)
    )
    ctx = SweepContext(
        project_id=PROJECT_ID,
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1)],
        state_reader=_PendingReader(),
        consult_dispatcher=dispatcher,
    )
    first = build_sweep_block(ctx)
    assert "failures" not in first, "the first tick cannot know yet"
    assert _wait_for(lambda: dispatcher.last_dispatch_error() is not None), (
        "the background failure was swallowed"
    )
    second = build_sweep_block(ctx)
    failures = second.get("failures") or []
    assert any("CONSULT_DISPATCH_BACKGROUND_FAILED" in failure for failure in failures), (
        failures
    )


# ── F3: an unreadable queue is the NAMED UNKNOWN, never zero ───────────────


def test_an_unreadable_queue_state_is_a_named_unknown_not_zero() -> None:
    """A failed read returns the named unknown — never a zeroed state.

    Mutation-meaningful: revert to the old ``return state`` and the state
    comes back ``readable=True`` with zeroed counters — this test goes RED.
    """

    class _BrokenEngine:
        """An engine whose every query raises."""

        def connect(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("the database is down")

    state = read_batch_consults(_BrokenEngine(), project_id=PROJECT_ID, batch_id="b1")
    assert state.readable is False
    assert state.unknown_reason is not None
    assert CONSULT_QUEUE_UNREADABLE in state.unknown_reason
    assert state.liveness is None


def test_the_provider_renders_the_unreadable_consult_state_as_unmeasurable() -> None:
    """The named unknown REACHES the block (plan §2.4 M12).

    Mutation-meaningful: ignore ``readable`` and the block renders the
    liveness as "the batch enqueued no consult" — a zeroed measurement —
    and this test goes RED.
    """
    from daemon.services.futurer_sweep.consult import BatchConsultState

    unreadable = BatchConsultState(
        readable=False,
        unknown_reason="%s(RuntimeError)" % CONSULT_QUEUE_UNREADABLE,
    )
    ctx = SweepContext(
        project_id=PROJECT_ID,
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1)],
        state_reader=_PendingReader(),
        consult_state_reader=lambda: unreadable,
    )
    block = build_sweep_block(ctx)
    value = block["consult_liveness_count"]["value"]
    assert value.startswith("UNMEASURABLE("), value
    assert CONSULT_QUEUE_UNREADABLE in value, value
    failures = block.get("failures") or []
    assert any(CONSULT_QUEUE_UNREADABLE in failure for failure in failures), failures
