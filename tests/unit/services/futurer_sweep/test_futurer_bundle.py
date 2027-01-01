"""T3 — the futurer BUNDLE tool: the factory gate and the batch binding.

The v0.33.8 cut ("the futurer consult dispatch is dead by design")
replaces the STAGED BUNDLE FILE with the consult JOB ROW: the
canonical facts ride ``job_queue_items.metadata`` and ONE bespoke,
TAG-BOUND read tool — ``futurer_bundle_read`` — reads them back.

THE MODULE UNDER TEST IS ``daemon/tools/futurer_bundle.py``.

THE CONTRACT THIS FILE PINS
---------------------------
* ``daemon.tools.futurer_bundle.create_futurer_bundle_tools`` — the factory,
  in the ``daemon/tools/futurer_history.py:212-218`` shape: the first
  positional argument is the seam the bundle is read through (the job-queue
  repository), then the keyword-only ``current_instance_id`` / ``agent_id``
  / ``agent_tag``.
* **THE FACTORY GATE** — the tool is built ONLY for ``agent_id ==
  "futurer"`` AND ``agent_tag == "consult"``.  Every other caller (the base
  ``futurer``, any other agent, any other tag) gets an EMPTY list, so the
  tool is not in ANY other agent's tool list at all and the empty-allow
  (default) universe cannot inherit it.
* **THE TOOL** — exactly ONE, named ``futurer_bundle_read``.  It returns
  ONLY the caller's OWN batch's facts: a call for batch B never returns
  batch A's facts.
* **THE OWNERSHIP GATE** — the row the idempotency key ADDRESSED must be
  provably the CALLER'S OWN row (the production admission write binds a
  consult row to the instance it spawns), and a row that fails the gate is
  REFUSED with the typed token ``CONSULT_BUNDLE_NOT_OWNED`` — never
  returned, never a silent zero.
* **THE ROW** — the consult job row, found by the EXISTING idempotency key
  ``futurer-sweep-consult:{project_id}:{batch_id}``
  (``daemon/services/futurer_sweep/consult.py:249-251``).

THE FIXTURE NEVER HARD-CODES THE CARRIER
-----------------------------------------
The rows are written by the PRODUCTION dispatcher (``ConsultDispatcher``),
so the metadata the tool reads back is EXACTLY what production writes — the
test does not guess the shape of the bundle carrier, it pins the BEHAVIOUR
(the tool returns the caller's own batch's facts and nobody else's).

THE ROWS ARE ADMITTED THE PRODUCTION WAY
----------------------------------------
The dispatcher enqueues with ``instance_id`` NULL (production writes a TASK
job with no target instance); the JOB PROCESSOR binds the instance at
ADMISSION (``JobQueueService.start_job`` → ``start_job_atomic_with_lock``)
and spawns the instance with exactly that id.  The fixture performs that
SAME repository write (``jobs._admit``) so the rows carry the same
production binding the ownership gate relies on — the fixture cannot invent
a binding production does not make.

THE SEAM
---------
The factory may take the job repository itself, the job-queue service's
``_repository``, or the manager.  The seam below answers all three, so the
test pins the BEHAVIOUR and not the wiring shape.
"""
from __future__ import annotations

import asyncio
import inspect
import json
from typing import Any

import pytest

from daemon.services.futurer_sweep.consult import ConsultDispatcher
from daemon.services.futurer_sweep.subjects import Subject

# THE MODULE UNDER TEST — the consult's own evidence bundle reader.
from daemon.tools.futurer_bundle import create_futurer_bundle_tools  # noqa: F401


#: The project the fixture's consults are enqueued under.
PROJECT_ID = "proj-futurer-bundle-test"

#: A SECOND project — the foreign batch lives here, so a read for it
#: crosses a project boundary (the strongest form of the over-reach).
OTHER_PROJECT_ID = "proj-futurer-bundle-other"

#: The instance the fixture's CALLER runs as.  Production binds a
#: consult row to the instance it admits (``start_job_atomic``), so the
#: caller's own row carries this id and no other row does.
CALLER_INSTANCE_ID = "inst-consult"

#: Another consult's instance — a row bound to THIS one is not the
#: caller's own row.
OTHER_INSTANCE_ID = "inst-other-consult"

#: The two batches — each with its OWN, unmistakable facts.
BATCH_A = "batch-bundle-a"
BATCH_B = "batch-bundle-b"
MARKER_A = "bundle-a-only-fact-marker"
MARKER_B = "bundle-b-only-fact-marker"

#: The FOREIGN batch — another batch id, in ANOTHER project.
FOREIGN_BATCH = "batch-bundle-foreign"
FOREIGN_MARKER = "bundle-foreign-only-fact-marker"


# ---------------------------------------------------------------------------
# The fixtures
# ---------------------------------------------------------------------------


class _FakeQueue:
    """A resolvable background queue."""

    def __init__(self, queue_id: str = "queue-background") -> None:
        self.queue_id = queue_id


class _FakeQueueRepo:
    """The queue-repository seam the dispatcher resolves against."""

    def __init__(self, queue: Any) -> None:
        self._queue = queue

    def get_by_name(self, project_id: str, name: str) -> Any:
        return self._queue


class _RowWritingJobQueueService:
    """A job-queue service that WRITES the row it was handed.

    The row's metadata is the EXACT metadata production produced, so the
    fixture never hard-codes the shape of the bundle carrier.

    THE ROW IS WRITTEN WITH ``instance_id`` NULL — exactly as production
    writes it: the dispatcher enqueues a TASK job with no target
    instance (``daemon/services/futurer_sweep/consult.py``), and the
    JOB PROCESSOR binds the instance at ADMISSION.  The fixture
    therefore performs that PRODUCTION admission write separately
    (:meth:`_admit`) — it does not invent a binding.
    """

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self._queue_repo = _FakeQueueRepo(_FakeQueue())
        self.rows: list[dict[str, Any]] = []

    async def enqueue(self, **kwargs: Any) -> Any:
        from daemon.repositories.job_queue.models import AdmissionState, JobItem
        from sqlmodel import Session

        job_id = "job-bundle-%d" % (len(self.rows) + 1)
        with Session(self.engine) as session:
            session.add(
                JobItem(
                    job_id=job_id,
                    agent_id=kwargs.get("agent_id") or "futurer",
                    agent_dir="agents/futurer[consult]",
                    message=kwargs.get("message") or "",
                    source=kwargs.get("source") or "futurer-sweep-consult",
                    project_id=kwargs.get("project_id"),
                    queue_id=None,
                    agent_tag=kwargs.get("agent_tag"),
                    priority=int(kwargs.get("priority") or 5),
                    admission_state=AdmissionState.QUEUED.value,
                    job_metadata=dict(kwargs.get("metadata") or {}),
                    idempotency_key=kwargs.get("idempotency_key"),
                    instance_id=None,
                )
            )
            session.commit()
        self.rows.append(kwargs)
        return type("_Job", (), {"job_id": job_id})()

    def _admit(self, job_id: str, instance_id: str) -> None:
        """Bind the row to an instance the way PRODUCTION admits a job.

        THE PRODUCTION ADMISSION WRITE: ``JobQueueService.start_job``
        calls ``JobRepository.start_job_atomic_with_lock``, whose UPDATE
        writes ``instance_id`` together with ``admission_state='active'``
        — and the job processor then spawns the instance with EXACTLY
        that id (``job_processor.py``: ``spawn_instance_with_mcp(...,
        instance_id=started_job.instance_id, ...)``).  So a RUNNING
        consult's own row carries its instance's id, and that is the
        binding the bundle read's ownership gate checks.

        This is the repository's OWN production method — not a
        hand-written UPDATE — so the fixture cannot drift from the
        production write it stands in for.
        """
        from daemon.repositories.job_queue.repository import JobRepository

        JobRepository(self.engine).start_job_atomic(job_id, instance_id)


class _BundleSeam:
    """The seam the bundle tool reads the consult row through.

    It answers every shape the factory may reasonably take: the job
    repository itself, the job-queue service's ``_repository``, or the
    manager (whose ``_job_queue_service.repository`` is the same
    repository).  The test pins the BEHAVIOUR, not the wiring shape.
    """

    def __init__(self, engine: Any, project_id: str) -> None:
        from daemon.repositories.job_queue.repository import JobRepository

        self.engine = engine
        self.project_id = project_id
        self._repo = JobRepository(engine)
        self._repository = self._repo
        self._queue_repo = self
        self._job_queue_service = self
        self.job_queue_service = self

    def find_by_idempotency_key(self, idempotency_key: str) -> Any:
        return self._repo.find_by_idempotency_key(idempotency_key)

    @property
    def repository(self) -> Any:
        return self._repo


@pytest.fixture
def bundle_engine() -> Any:
    """An in-memory SQLite engine carrying the job-queue tables."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool
    from sqlmodel import SQLModel

    from daemon.repositories.job_queue.models import JobItem  # noqa: F401

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(
        engine, tables=[SQLModel.metadata.tables["job_queue_items"]]
    )
    yield engine
    engine.dispose()


@pytest.fixture
def seam(bundle_engine: Any) -> _BundleSeam:
    """The bundle read seam."""
    return _BundleSeam(bundle_engine, PROJECT_ID)


# ---------------------------------------------------------------------------
# The helpers
# ---------------------------------------------------------------------------


def _build_tools(seam: Any, *, agent_id: str, agent_tag: str | None) -> list:
    """Call the factory with ONLY the keyword arguments it declares."""
    params = inspect.signature(create_futurer_bundle_tools).parameters
    accepts_any = any(
        param.kind is inspect.Parameter.VAR_KEYWORD for param in params.values()
    )
    kwargs: dict[str, Any] = {}
    for name, value in (
        ("current_instance_id", CALLER_INSTANCE_ID),
        ("agent_id", agent_id),
        ("agent_tag", agent_tag),
        ("project_id", PROJECT_ID),
    ):
        if accepts_any or name in params:
            kwargs[name] = value
    return create_futurer_bundle_tools(seam, **kwargs)


def _call_tool(tool: Any, kwargs: dict[str, Any]) -> Any:
    """Call ONE tool with ``kwargs`` (sync or async, never raising)."""
    try:
        return tool.invoke(kwargs)
    except NotImplementedError:
        return asyncio.run(tool.ainvoke(kwargs))


def _invoke_bundle_read(
    tool: Any, *, batch_id: str, project_id: str = PROJECT_ID
) -> Any:
    """Read one batch's bundle — the argument shape is discovered, not assumed."""
    attempts = (
        {"batch_id": batch_id, "project_id": project_id},
        {"batch_id": batch_id},
        {"batch": batch_id, "project_id": project_id},
        {"batch": batch_id},
        {"batch_id": batch_id, "project": project_id},
        {},
    )
    last: Exception | None = None
    for kwargs in attempts:
        try:
            result = _call_tool(tool, kwargs)
        except Exception as exc:  # noqa: BLE001 — the shape is discovered
            last = exc
            continue
        if inspect.isawaitable(result):
            result = asyncio.run(result)
        return result
    raise AssertionError(
        "the bundle read tool could not be invoked at all (last error: %r)" % (last,)
    )


def _as_text(result: Any) -> str:
    """The tool's answer as TEXT — the shape is not pinned, the CONTENT is."""
    if isinstance(result, str):
        return result
    try:
        return json.dumps(result, default=str, sort_keys=True)
    except Exception:  # noqa: BLE001
        return str(result)


async def _enqueue_batch(jobs: _RowWritingJobQueueService, *, batch_id: str, marker: str,
                          subject_id: str, instance_id: str = CALLER_INSTANCE_ID,
                          project_id: str = PROJECT_ID) -> str:
    """Enqueue ONE consult batch through the PRODUCTION dispatcher.

    The row is then ADMITTED the way production admits it — the
    repository's own ``start_job_atomic`` write binds the instance id
    onto the row (``jobs._admit``) — so the fixture's rows carry the
    SAME production binding the running consult's own row carries.

    Returns the job id of the admitted row.
    """
    dispatcher = ConsultDispatcher(jobs, project_id=project_id)
    subject = Subject(
        kind="board-item",
        id=subject_id,
        title="subject %s" % batch_id,
        facts={"marker": marker, "status": "todo", "priority": 3},
        digest="%064x" % (abs(hash(batch_id)) % (16**64)),
        priority=3,
    )
    outcome = await dispatcher.enqueue(
        [subject], batch_id=batch_id, timestamp="2026-01-01T00:00:00+00:00"
    )
    assert outcome.enqueued or outcome.scheduled, (
        "the fixture's dispatch must have been handed off; got %r"
        % (outcome.status,)
    )
    job_id = "job-bundle-%d" % len(jobs.rows)
    jobs._admit(job_id, instance_id)
    return job_id


# ---------------------------------------------------------------------------
# T3a — THE FACTORY GATE
# ---------------------------------------------------------------------------


def test_T3a_the_factory_gate_builds_the_tool_ONLY_for_the_futurer_consult_profile(
    seam: Any,
):
    """The consult profile builds EXACTLY ONE tool; nobody else builds any.

    This is the whole authorization story: the factory gate means the tool
    is not even present in another agent's tool list, so no agent's
    resolved surface grows and the empty-allow (default) universe cannot
    inherit it.  The grant reaches it by naming the literal tool name in
    the profile's ``tools.allow``.
    """
    tools = _build_tools(seam, agent_id="futurer", agent_tag="consult")
    assert len(tools) == 1, (
        "the consult profile must build exactly ONE tool; got %r"
        % ([getattr(t, "name", t) for t in tools],)
    )
    assert getattr(tools[0], "name", None) == "futurer_bundle_read", (
        "the tool must be named futurer_bundle_read; got %r"
        % (getattr(tools[0], "name", None),)
    )

    # The base futurer (no tag) -> EMPTY.
    assert _build_tools(seam, agent_id="futurer", agent_tag=None) == [], (
        "the base futurer must NOT gain futurer_bundle_read"
    )
    # A WRONG tag -> EMPTY.
    for wrong_tag in ("v2", "consult-v2", "history", ""):
        assert _build_tools(seam, agent_id="futurer", agent_tag=wrong_tag) == [], (
            "the futurer with tag %r must NOT gain futurer_bundle_read"
            % (wrong_tag,)
        )
    # EVERY other agent id -> EMPTY (with and without the consult tag).
    for other in (
        "ari",
        "watcher",
        "leader",
        "developer",
        "governor",
        "explorer",
        "writer",
        "futurer_history",
    ):
        assert _build_tools(seam, agent_id=other, agent_tag=None) == [], (
            "%s must NOT gain futurer_bundle_read" % other
        )
        assert _build_tools(seam, agent_id=other, agent_tag="consult") == [], (
            "%s[consult] must NOT gain futurer_bundle_read" % other
        )


# ---------------------------------------------------------------------------
# T3b — THE BATCH BINDING: the tool returns ONLY the caller's own batch
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_T3b_the_tool_returns_ONLY_the_callers_own_batch_facts(
    seam: Any, bundle_engine: Any
):
    """A call for batch B must NOT return batch A's facts.

    The bundle is the FROZEN, DIGEST-CONSISTENT snapshot the advice is
    keyed to — so a read that could reach ANOTHER batch's facts would
    break the digest<->facts binding the whole design exists to keep.

    The rows are written by the PRODUCTION dispatcher, so the fixture
    never hard-codes the shape of the carrier.

    THE ROWS ARE ADMITTED THE PRODUCTION WAY: the caller's own row
    (batch B) is bound to the CALLER's instance, and batch A's row is
    bound to ANOTHER instance — so the caller can read its own facts
    and NOTHING else.
    """
    jobs = _RowWritingJobQueueService(bundle_engine)
    await _enqueue_batch(
        jobs,
        batch_id=BATCH_A,
        marker=MARKER_A,
        subject_id="wi-bundle-a",
        instance_id=OTHER_INSTANCE_ID,
    )
    await _enqueue_batch(
        jobs, batch_id=BATCH_B, marker=MARKER_B, subject_id="wi-bundle-b"
    )
    assert len(jobs.rows) == 2, "the fixture must have written BOTH batches"

    tools = _build_tools(seam, agent_id="futurer", agent_tag="consult")
    assert len(tools) == 1
    tool = tools[0]

    text = _as_text(_invoke_bundle_read(tool, batch_id=BATCH_B))

    assert MARKER_B in text, (
        "the read must return batch B's own facts (marker %r missing from %r)"
        % (MARKER_B, text)
    )
    assert MARKER_A not in text, (
        "the read must NOT return batch A's facts (marker %r leaked into %r)"
        % (MARKER_A, text)
    )


@pytest.mark.asyncio
async def test_T3c_a_read_for_a_FOREIGN_batch_is_REFUSED_and_leaks_nothing(
    seam: Any, bundle_engine: Any
):
    """A read for ANOTHER batch — in ANOTHER project — is REFUSED.

    THE OVER-REACH THIS CLOSES: the idempotency key is built from the
    CALLER's ``project_id`` and ``batch_id``, so before the ownership
    gate a caller could NAME a foreign batch and be handed that batch's
    frozen facts — breaking the digest<->facts binding for every
    consult that asked for them.

    The key ADDRESSES a row; it does not AUTHORIZE one.  The gate
    proves the addressed row is the CALLER'S OWN row (the production
    admission write binds a consult row to the instance it spawns), and
    the refusal is TYPED and LOUD — never a silent empty answer, and
    never the foreign facts.
    """
    jobs = _RowWritingJobQueueService(bundle_engine)
    # The caller's own batch — admitted under the CALLER's instance.
    await _enqueue_batch(
        jobs, batch_id=BATCH_B, marker=MARKER_B, subject_id="wi-bundle-b"
    )
    # Another batch in the CALLER'S OWN PROJECT — its metadata batch id
    # and project MATCH the request, so ONLY the instance binding can
    # refuse it.
    await _enqueue_batch(
        jobs,
        batch_id=BATCH_A,
        marker=MARKER_A,
        subject_id="wi-bundle-a",
        instance_id=OTHER_INSTANCE_ID,
    )
    # The FOREIGN batch — another batch id, in ANOTHER project, admitted
    # under ANOTHER instance (exactly what a real second consult's row
    # looks like).
    await _enqueue_batch(
        jobs,
        batch_id=FOREIGN_BATCH,
        marker=FOREIGN_MARKER,
        subject_id="wi-bundle-foreign",
        instance_id=OTHER_INSTANCE_ID,
        project_id=OTHER_PROJECT_ID,
    )
    assert len(jobs.rows) == 3, "the fixture must have written ALL THREE batches"

    tools = _build_tools(seam, agent_id="futurer", agent_tag="consult")
    assert len(tools) == 1
    tool = tools[0]

    # LEG 1 — the SAME project, another batch: the row's own batch id and
    # project MATCH the request, so the INSTANCE BINDING is the only
    # thing that can refuse it.  (Pre-fix the row's metadata matched the
    # request, so this read handed over the other batch's facts.)
    same_project = _as_text(_invoke_bundle_read(tool, batch_id=BATCH_A))
    assert MARKER_A not in same_project, (
        "a read for another batch in the caller's OWN project must NOT "
        "return that batch's facts (marker %r leaked into %r)"
        % (MARKER_A, same_project)
    )
    assert "CONSULT_BUNDLE_NOT_OWNED" in same_project, (
        "the refusal must be TYPED and loud (CONSULT_BUNDLE_NOT_OWNED); "
        "got %r" % (same_project,)
    )

    # LEG 2 — the FOREIGN batch: another batch id, in ANOTHER project.
    foreign = _as_text(
        _invoke_bundle_read(tool, batch_id=FOREIGN_BATCH, project_id=OTHER_PROJECT_ID)
    )
    assert FOREIGN_MARKER not in foreign, (
        "a read for a FOREIGN batch must NOT return that batch's facts "
        "(marker %r leaked into %r)" % (FOREIGN_MARKER, foreign)
    )
    assert "CONSULT_BUNDLE_NOT_OWNED" in foreign, (
        "the refusal must be TYPED and loud (CONSULT_BUNDLE_NOT_OWNED); "
        "got %r" % (foreign,)
    )

    # The refusal must not substitute the caller's own facts either.
    assert MARKER_B not in same_project and MARKER_B not in foreign, (
        "a refused read must return NO facts at all (the caller's own "
        "marker %r must not appear); got %r / %r"
        % (MARKER_B, same_project, foreign)
    )


@pytest.mark.asyncio
async def test_T3d_the_ownership_gate_is_documented_in_the_tool_doc(
    seam: Any, bundle_engine: Any
):
    """THE OWNERSHIP GATE IS DOCUMENTED — the docstring claims it.

    A tool whose docstring says it returns ONLY the caller's own facts
    while the code returns whatever the key addressed is a lie the
    agent reads.  The doc MUST name the refusal the code raises.
    """
    import daemon.tools.futurer_bundle as fb

    tools = _build_tools(seam, agent_id="futurer", agent_tag="consult")
    assert len(tools) == 1
    doc = getattr(tools[0], "_full_doc_", "") or ""

    assert "CONSULT_BUNDLE_NOT_OWNED" in doc, (
        "the tool's doc must name the ownership refusal it raises; got %r"
        % (doc,)
    )
    module_doc = fb.__doc__ or ""
    assert "CONSULT_BUNDLE_NOT_OWNED" in module_doc, (
        "the module doc must name the ownership refusal; got %r"
        % (module_doc,)
    )
