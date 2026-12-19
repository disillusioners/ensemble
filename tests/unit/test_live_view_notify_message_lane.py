"""THE SIDECAR NOTIFY MESSAGE LANE — the door, the trap it closes, the cap.

THE PAIR (both legs are GREEN; the pair is a PERMANENT guard):

* ``test_red_leg_the_task_less_shape_pins_a_slot_and_starves_its_creator``
  — the CHARACTERIZATION of the trap the Emperor's ruling closes. The OLD
  shape (a ``job_type="message"`` JobItem with NO ``task`` row) is claimed
  by MAIN into ACTIVE, holds a ``job_locks`` slot, and NEVER finalizes —
  the terminal transition (``JobFeedbackObserver``) has no Task to key on.
  The second notify for the SAME creator is then DECLINED by the
  claim-gate sibling belt (``daemon/services/job_queue_service.py``
  :5209-5288) ⇒ ONE stuck notify pins ONE slot AND starves that creator.
  FIVE distinct creators pin all five ``system_parallel_queue`` slots
  (``concurrency_limit=5``) ⇒ the project's parallel queue is blocked.

* ``test_green_leg_the_door_shape_writes_the_task_and_releases_the_slot``
  — the shipped door: N>=10 notifies with DISTINCT answer-set hashes write
  MessageQueue + Task + JobItem (``JobItem.job_id == Task.work_id``), MAIN's
  claim succeeds, the terminal write releases the slot ⇒ ``job_locks == 0``
  and NO Task-less JobItem survives. Run with the creator MID-TURN and IDLE.

THE FENCES CARRIED BY THE RUN (never by a glob — ``env -u POSTGRES_*`` is a
SILENT NO-OP because bash does not glob env names, so a "fenced" run can hit
the LIVE database)::

    env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \\
        -u POSTGRES_HOST -u POSTGRES_PORT \\
        ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \\
        PYTHONDONTWRITEBYTECODE=1 \\
        pytest tests/unit/test_live_view_notify_message_lane.py

The scratch root is a mktemp-style directory OUTSIDE the repo and OUTSIDE
``$HOME``; the fixture ASSERTS the shape rather than assuming it (the house
rule — two live installs were deleted by an unfenced HOME-shaped fixture).
"""

from __future__ import annotations

import importlib
import pkgutil
import shutil
import tempfile
import types
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

REPO_ROOT = Path(__file__).resolve().parents[2]


def _ns(**kwargs):
    """A plain attribute bag — the config double."""
    return types.SimpleNamespace(**kwargs)


def _stub_config(
    *,
    enabled: bool = True,
    db_path: str | None = None,
    notify_max_per_hour: int = 5,
):
    """The config double the standalone's factory + lifespan read.

    Mirrors ``tests/unit/test_standalone_public_role.py``'s double (the
    standalone's factory + lifespan read exactly these attributes) plus the
    notify-cap section this lane owns. The daemon port is ``0`` (falsy) so
    the version-parity probe NEVER touches the network.
    """
    return _ns(
        daemon=_ns(host="127.0.0.1", port=0),
        live_views=_ns(
            enabled=enabled,
            external_base_url=None,
            trusted_front=False,
            standalone_role="public-surface",
            standalone_bind_host="127.0.0.1",
            standalone_bind_port=9850,
            passcode_lockout_threshold=10,
            verify_rate_limit_capacity=100,
            verify_rate_limit_refill_per_minute=100,
            passcode_grant_ttl_seconds=86400,
            roots={},
        ),
        live_view_notify_cap=_ns(
            enabled=True,
            max_per_hour=notify_max_per_hour,
            window_seconds=3600,
        ),
        auth=_ns(enabled=False),
        services=_ns(tmp_image_store_max_bytes=1024 * 1024),
        persistence=_ns(db_path=db_path or "./data/instances.db"),
        job_system=None,
    )


def _provision_scratch_schema(db_path) -> None:
    """Emit the full SQLModel schema onto a scratch SQLite database.

    O3 (round-5 ruling): the sidecar's repository constructions run with
    ``create_tables=False`` — the internet-facing process must never
    ``create_all`` on the SHARED database. The scratch DB therefore
    provisions its OWN schema here.
    """
    from sqlalchemy import create_engine
    from sqlmodel import SQLModel

    import daemon.repositories as _repos_pkg

    for info in pkgutil.walk_packages(
        _repos_pkg.__path__, _repos_pkg.__name__ + "."
    ):
        if info.name.endswith("models") or info.name.endswith("_models"):
            importlib.import_module(info.name)
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        SQLModel.metadata.create_all(engine)
    finally:
        engine.dispose()


@pytest.fixture(scope="module")
def scratch_root():
    """A scratch root OUTSIDE the repo and OUTSIDE ``$HOME``.

    The house rule: a test must NEVER resolve a live-shaped path. The
    shape is ASSERTED here rather than assumed.
    """
    root = Path(
        tempfile.mkdtemp(
            prefix="ensemble-notify-lane-", dir=tempfile.gettempdir()
        )
    )
    home = Path.home().resolve()
    resolved = root.resolve()
    assert REPO_ROOT.resolve() not in resolved.parents, (
        f"the scratch root must live OUTSIDE the repo: {resolved}"
    )
    assert home not in resolved.parents and resolved != home, (
        f"the scratch root must not be HOME-derived: {resolved}"
    )
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
async def public_surface(scratch_root):
    """Boot the REAL public-surface app (factory + role lifespan).

    The lifespan runs INSIDE this test's event loop (Starlette's
    ``lifespan_context``) so the queue service's event loop and the test's
    are the SAME loop. Fenced: scratch SQLite outside the repo and HOME, a
    throwaway Fernet key, the install-dir resolution pinned off, and the
    boot-sweep / RAM guard pinned EXPLICITLY at 0 (never ``env -u``).

    The notify cap ships at its default (5 per rolling hour per view).
    """
    async with _boot_public_surface(scratch_root, max_per_hour=5) as app:
        yield app


@pytest.fixture
async def uncapped_surface(scratch_root):
    """The same boot with the notify cap RAISED.

    The GREEN leg drives N>=10 notifies on ONE view — the shipped cap
    (5 per rolling hour) would refuse the sixth, so the leg runs with
    the cap raised. The cap itself is proved by its own leg (the
    default posture).
    """
    async with _boot_public_surface(scratch_root, max_per_hour=100) as app:
        yield app


@asynccontextmanager
async def _boot_public_surface(scratch_root, *, max_per_hour: int):
    """Boot the real public surface in THIS event loop."""
    from daemon import standalone_public_lifespan as lifespan_module
    from daemon.standalone_public_app import create_public_surface_app

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(
        "SYSTEM_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii")
    )
    monkeypatch.setattr(lifespan_module, "_resolve_install_dir", lambda: None)
    monkeypatch.setenv("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "0")
    monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
    # MA-9: off-Postgres fence — scrub ambient POSTGRES_* one variable at
    # a time (``env -u POSTGRES_*`` is a SILENT NO-OP) so the sidecar
    # never silently flips to Postgres.
    for _pg in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(_pg, raising=False)
    # ambient data-dir scrub (mirrors the role suite).
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    try:
        # A FRESH scratch DB per test — the counts are the measuring
        # stick, so they must never inherit another test's rows.
        root = scratch_root / f"notify-lane-{uuid.uuid4().hex[:8]}"
        root.mkdir(parents=True, exist_ok=True)
        cfg = _stub_config(
            db_path=str(root / "instances.db"),
            notify_max_per_hour=max_per_hour,
        )
        _provision_scratch_schema(root / "instances.db")
        app = create_public_surface_app(cfg, data_dir=root)
        async with app.router.lifespan_context(app):
            assert app.state.engine.url.get_backend_name() == "sqlite", (
                app.state.engine.url
            )
            yield app
    finally:
        try:
            from daemon.registry import get_registry

            get_registry().clear_custom_agents()
        except Exception:  # noqa: BLE001
            pass
        monkeypatch.undo()


async def _seed_creators(app, count: int = 6) -> list[str]:
    """Seed ``count`` creator Instance rows + the system parallel queue.

    The MAIN provisions the system queues at ITS startup; the sidecar only
    CONSUMES them, so a scratch sidecar DB gets its own copy — the same row
    ``JobQueueMgmtService.auto_provision_system_queues`` writes for
    ``system_parallel_queue`` (``concurrency_limit=5``).
    """
    from daemon.constants import SYSTEM_DEFAULT_PROJECT_ID
    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.queue_repository import JobQueueRepository
    from sqlmodel import Session

    engine = app.state.engine
    _seed_system_parallel_queue(app)
    creator_ids: list[str] = []
    with Session(engine) as session:
        for _ in range(count):
            instance_id = str(uuid.uuid4())
            session.add(
                Instance(
                    instance_id=instance_id,
                    agent_id="developer",
                    agent_dir=str((REPO_ROOT / "agents" / "developer").resolve()),
                )
            )
            creator_ids.append(instance_id)
        session.commit()
    return creator_ids


def _counts(app, tag: str) -> dict[str, int]:
    """The measuring stick: ``(job_queue_items, job_locks, message_queue,
    task, instance_ops_audit)``.

    ``instance_ops_audit`` is the AUDITED zero-row witness (2026-12-19
    reviewer ride-along): the door's refusals must write NOTHING — not
    even an audit row (a refusal is not an instance operation). The
    table is provisioned by ``_provision_scratch_schema`` (it walks
    every ``daemon.repositories.*models`` module, which includes
    ``instance_ops.models``), so a MISSING table raises here instead of
    silently counting as zero.
    """
    engine = app.state.engine
    with engine.connect() as conn:
        return {
            table: int(
                conn.execute(
                    text(f"SELECT COUNT(*) FROM {table}")
                ).scalar_one()
            )
            for table in (
                "job_queue_items",
                "job_locks",
                "message_queue",
                "task",
                "instance_ops_audit",
            )
        }


def _job_rows(app) -> list[dict]:
    """Every JobItem row, as dicts (admission_state + the linkage columns)."""
    engine = app.state.engine
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT j.job_id, j.admission_state, j.instance_id, "
                "j.idempotency_key, t.id AS task_id, t.work_id "
                "FROM job_queue_items j "
                "LEFT JOIN task t ON t.work_id = j.job_id"
            )
        ).all()
    return [
        {
            "job_id": r[0],
            "admission_state": r[1],
            "instance_id": r[2],
            "idempotency_key": r[3],
            "task_id": r[4],
            "task_work_id": r[5],
        }
        for r in rows
    ]


async def _enqueue_taskless_shape(app, instance_id: str, key: str):
    """The OLD (interim-A predecessor) shape: a MESSAGE JobItem with NO Task.

    This is exactly what the round-5 D1 wiring did: the sidecar's shim
    delegated to the enqueue-only queue service, which wrote a JobItem and
    NOTHING else — no MessageQueue row, no Task row. The terminal transition
    (the MAIN's ``JobFeedbackObserver``) needs a Task ⇒ the row never
    terminalizes ⇒ its ``job_locks`` slot is never released.
    """
    from daemon.constants import SYSTEM_DEFAULT_PROJECT_ID

    return await app.state.job_queue_service.enqueue(
        agent_id="developer",
        message="[live-view interactive] task-less signal",
        source="live-view-interactive",
        project_id=SYSTEM_DEFAULT_PROJECT_ID,
        job_type="message",
        instance_id=instance_id,
        idempotency_key=key,
    )


def _build_door(app):
    """Build the door over the booted sidecar's engine + repositories."""
    from daemon.repositories import create_instance_repository
    from daemon.repositories.factory import create_message_queue_repository
    from daemon.repositories.task.repository import TaskRepository
    from daemon.services.sidecar_message_lane import PublicSurfaceMessageLane

    engine = app.state.engine
    return PublicSurfaceMessageLane(
        engine=engine,
        instance_repository=create_instance_repository(
            engine=engine, create_tables=False
        ),
        job_queue_service=app.state.job_queue_service,
        task_repository=TaskRepository(engine=engine),
        queue_repository=create_message_queue_repository(
            engine=engine, create_tables=False
        ),
        config=None,
    )


def _seed_system_parallel_queue(app) -> None:
    """Seed the project's ``system_parallel_queue`` (``concurrency_limit=5``).

    The MAIN provisions the system queues at ITS startup; the sidecar only
    CONSUMES them, so a scratch sidecar DB gets its own copy — the same
    row ``JobQueueMgmtService.auto_provision_system_queues`` writes.
    """
    from daemon.constants import SYSTEM_DEFAULT_PROJECT_ID
    from daemon.repositories.job_queue.queue_repository import JobQueueRepository

    JobQueueRepository(engine=app.state.engine).create(
        project_id=SYSTEM_DEFAULT_PROJECT_ID,
        queue_name="system_parallel_queue",
        queue_type="parallel",
        concurrency_limit=5,
        is_system=True,
    )


def _seed_creator_with_status(app, status: str) -> str:
    """Seed one creator Instance row with an explicit status."""
    return _seed_creator_with_agent(app, "developer", status)


def _seed_creator_with_agent(app, agent_id: str, status: str) -> str:
    """Seed one creator Instance row with an explicit agent + status."""
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session

    _seed_system_parallel_queue(app)
    instance_id = str(uuid.uuid4())
    with Session(app.state.engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id=agent_id,
                agent_dir=str((REPO_ROOT / "agents" / "developer").resolve()),
                status=status,
            )
        )
        session.commit()
    return instance_id


def _mark_superseded(app, instance_id: str) -> None:
    """Write the supersession tombstone (the fence reads ROW EXISTENCE)."""
    from daemon.repositories.supersession.models import InstanceSupersession
    from sqlmodel import Session

    with Session(app.state.engine) as session:
        session.add(
            InstanceSupersession(
                predecessor_instance_id=instance_id,
                successor_instance_id=str(uuid.uuid4()),
                binding_source_id="probe",
                binding_external_user_id="probe",
                status="committed",
            )
        )
        session.commit()


def _creator_status(app, instance_id: str) -> str | None:
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session

    with Session(app.state.engine) as session:
        row = session.get(Instance, instance_id)
        return None if row is None else row.status


def _task_rows(app) -> list[tuple]:
    """Every Task row: ``(id, status, work_id, instance_id)``."""
    with app.state.engine.connect() as conn:
        return conn.execute(
            text("SELECT id, status, work_id, instance_id FROM task")
        ).all()


class TestTheTaskLessTrapIsReal:
    """THE RED LEG — the characterization the ruling closes.

    The OLD shape is characterised HERE so the GREEN leg's guarantee is
    never a claim without a measured counter-shape: one stuck notify pins
    ONE slot (not five) and starves ITS creator (the sibling belt), and
    FIVE DISTINCT creators are what pin all five parallel-queue slots.
    """

    async def test_red_leg_the_task_less_shape_pins_a_slot_and_starves_its_creator(
        self, public_surface
    ):
        app = public_surface
        creators = await _seed_creators(app, count=6)
        queue_service = app.state.job_queue_service

        # ── notify #1 for creator #0 — the OLD Task-less shape ──
        job = await _enqueue_taskless_shape(
            app, creators[0], "qa-notify:redview:hash1"
        )
        started = await queue_service.start_job(job.job_id)
        assert started is not None, "the first notify must be CLAIMED by MAIN"
        counts = _counts(app, "red")
        assert counts["job_locks"] == 1, (
            f"the claimed notify must hold exactly ONE job_locks slot: {counts}"
        )

        # the JobItem is ACTIVE and has NO Task row — the terminal transition
        # has nothing to key on ⇒ the slot is never released.
        rows = _job_rows(app)
        claimed = [r for r in rows if r["job_id"] == job.job_id]
        assert len(claimed) == 1, claimed
        assert claimed[0]["admission_state"] == "active", claimed
        assert claimed[0]["task_id"] is None, (
            "the OLD shape writes NO Task row — the trap's defining fact: "
            f"{claimed}"
        )
        assert counts["message_queue"] == 0, (
            f"the OLD shape writes NO MessageQueue row either: {counts}"
        )

        # ── notify #2 for the SAME creator — DECLINED (sibling belt) ──
        job2 = await _enqueue_taskless_shape(
            app, creators[0], "qa-notify:redview:hash-declined"
        )
        started2 = await queue_service.start_job(job2.job_id)
        assert started2 is None, (
            "the second notify for the same creator must be DECLINED while "
            "the first one is stuck ACTIVE — one stuck notify STARVES its "
            "creator"
        )
        counts = _counts(app, "red")
        assert counts["job_locks"] == 1, (
            f"the declined notify must NOT take a second slot: {counts}"
        )
        rows = _job_rows(app)
        starved = [r for r in rows if r["job_id"] == job2.job_id]
        assert starved[0]["admission_state"] == "queued", (
            f"the declined notify stays QUEUED (never claimed): {starved}"
        )

        # ── FIVE DISTINCT creators pin all FIVE parallel-queue slots ──
        for index, creator in enumerate(creators[1:5], start=3):
            extra = await _enqueue_taskless_shape(
                app, creator, f"qa-notify:redview:hash{index}"
            )
            assert await queue_service.start_job(extra.job_id) is not None, (
                "a distinct creator's notify must be CLAIMED (its own slot)"
            )
        counts = _counts(app, "red")
        assert counts["job_locks"] == 5, (
            f"five distinct creators must pin all five slots: {counts}"
        )

        # ── the parallel queue is now BLOCKED for everyone else ──
        sixth = await _enqueue_taskless_shape(
            app, creators[5], "qa-notify:redview:hash-sixth"
        )
        assert await queue_service.start_job(sixth.job_id) is None, (
            "the sixth claim must be REFUSED — the project's parallel queue "
            "is blocked until restart"
        )
        counts = _counts(app, "red")
        assert counts["job_locks"] == 5, counts

        # ── and NO notify ever finalized: every Task-less row is stuck ──
        rows = _job_rows(app)
        assert all(r["task_id"] is None for r in rows), (
            f"the trap's rows all lack a Task: {rows}"
        )
        stuck = [
            r for r in rows if r["admission_state"] == "active"
        ]
        assert len(stuck) == 5, (
            f"five rows are stuck ACTIVE holding their slots: {stuck}"
        )
        print(
            "[RED LEG] job_queue_items=%(job_queue_items)d "
            "job_locks=%(job_locks)d message_queue=%(message_queue)d "
            "task=%(task)d" % counts
        )

class TestTheDoor:
    """THE DOOR — the narrow typed door onto the shared message lane.

    TWO invariants — one per kind of leg:

    * the REFUSAL legs (wrong origin / missing creator / superseded
      creator / TERMINATED creator) assert the SAME invariant: a
      refusal writes NOTHING (no MessageQueue row, no Task row, no
      JobItem row) and never revives the creator;
    * the REVIVAL legs (a ``completed`` / ``error`` / ``failed`` creator)
      assert the OPPOSITE of a refusal: the shared lane writes the lane
      rows (MessageQueue + Task + JobItem) and DOES revive the terminal
      creator (status → ``running``) through the shared prelude.

    A ``terminated`` creator is NOT one of the revival legs: termination
    is a DELIBERATE act (the 2026-12-19 front-door ruling) and the
    public door REFUSES it with its own slug
    ``creator_instance_terminated``.
    """

    async def test_the_door_writes_the_shared_message_lane_rows(self, public_surface):
        """THE POSITIVE — the door writes what MAIN's notify writes."""
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        door = _build_door(app)

        result = await door.enqueue_creator_signal(
            instance_id=creator,
            message="[live-view interactive] door probe",
            source="live-view-interactive",
            idempotency_key="qa-notify:doorprobe:hash1",
        )
        assert result.job_id, result

        rows = _job_rows(app)
        assert len(rows) == 1, rows
        row = rows[0]
        assert row["admission_state"] == "queued", row
        # THE LINKAGE CONTRACT — the row MAIN's observer keys on:
        # ``JobItem.job_id == Task.work_id``.
        assert row["task_id"] is not None, (
            f"the door MUST write the Task row (the trap's defining fact): {row}"
        )
        assert row["task_work_id"] == row["job_id"], (
            f"JobItem.job_id must equal Task.work_id: {row}"
        )
        counts = _counts(app, "door")
        assert counts["message_queue"] == 1, counts
        assert counts["task"] == 1, counts
        assert counts["job_locks"] == 0, counts
        print(
            "[DOOR POSITIVE] job_queue_items=%(job_queue_items)d "
            "job_locks=%(job_locks)d message_queue=%(message_queue)d "
            "task=%(task)d" % counts
        )

    async def test_the_door_refuses_a_wrong_origin_with_zero_rows(self, public_surface):
        """THE NEGATIVE CONTROL — only the notify origin is accepted."""
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        door = _build_door(app)

        from daemon.services.sidecar_message_lane import CreatorSignalRefused

        with pytest.raises(CreatorSignalRefused) as excinfo:
            await door.enqueue_creator_signal(
                instance_id=creator,
                message="[live-view interactive] wrong origin",
                source="internal_agent:someone-else",
                idempotency_key="qa-notify:doorprobe:wrong-origin",
            )
        assert excinfo.value.reason == "wrong_origin", excinfo.value
        counts = _counts(app, "door")
        assert counts == {
            "job_queue_items": 0,
            "job_locks": 0,
            "message_queue": 0,
            "task": 0,
            "instance_ops_audit": 0,
        }, counts

    async def test_the_door_refuses_a_missing_creator_with_zero_rows(self, public_surface):
        """THE NEGATIVE CONTROL — a missing creator writes nothing."""
        app = public_surface
        door = _build_door(app)

        from daemon.services.sidecar_message_lane import CreatorSignalRefused

        with pytest.raises(CreatorSignalRefused) as excinfo:
            await door.enqueue_creator_signal(
                instance_id=str(uuid.uuid4()),
                message="[live-view interactive] missing creator",
                source="live-view-interactive",
                idempotency_key="qa-notify:doorprobe:missing",
            )
        assert excinfo.value.reason == "creator_instance_not_found", excinfo.value
        counts = _counts(app, "door")
        assert counts["job_queue_items"] == 0, counts
        assert counts["task"] == 0, counts
        # the audited zero-row witness: a refusal writes NO audit row either
        assert counts["instance_ops_audit"] == 0, counts

    async def test_the_door_revives_a_terminal_creator_through_the_shared_lane(self, public_surface):
        """FULL DELEGATION (Emperor's ruling, 2026-12-19) — a ``completed`` creator IS revived.

        The shared prelude's ``is_terminal_revival`` branch is the SOLE
        wake/refuse authority, exactly as for the FE router path; the
        door carries NO status taxonomy of its own. ``completed`` is a
        chat-bound creator's BETWEEN-TURNS status, so refusing it refused
        a LIVE creator (the measured RED).

        THE ONE EXCEPTION (the 2026-12-19 front-door ruling): a
        ``terminated`` creator is REFUSED at the door (a deliberate act
        — its own slug ``creator_instance_terminated``); see
        ``TestTheTerminalStatuses::test_the_door_refuses_a_terminated_creator_with_zero_rows``.
        """
        app = public_surface
        creator = _seed_creator_with_status(app, "completed")
        door = _build_door(app)

        result = await door.enqueue_creator_signal(
            instance_id=creator,
            message="[live-view interactive] terminal creator",
            source="live-view-interactive",
            idempotency_key="qa-notify:doorprobe:terminal",
        )
        assert result.job_id, result
        assert result.creator_signal == "queued", result
        counts = _counts(app, "door")
        assert counts["job_queue_items"] == 1, counts
        assert counts["task"] == 1, counts
        assert counts["message_queue"] == 1, counts
        assert _creator_status(app, creator) == "running", (
            "the terminal creator must be revived by the shared prelude"
        )

    @pytest.mark.parametrize("status", ["idle", "completed", "terminated"])
    async def test_the_door_refuses_a_superseded_creator_without_reviving_it(
        self, public_surface, status
    ):
        """THE SUPERSESSION FENCE — inherited from the shared prelude.

        The fence (G1) fires INSIDE the shared lane's prelude ⇒ the
        transaction aborts with NO commit ⇒ zero rows, and the creator
        is NOT revived. The fence's RELEASE semantics are untouched —
        the door only inherits the gate (it never calls a releaser).

        WHY THE TERMINAL LEGS (``completed`` / ``terminated``) EXIST:
        they pin the BEHAVIOURAL guarantee — a superseded terminal
        creator is refused, its status unchanged, zero rows written —
        and they would catch a G1 reorder that CROSSES the commit
        boundary. They do NOT pin fence-before-flip ordering INSIDE the
        transaction: the fence and the ``is_terminal_revival`` flip run
        in ONE ``WriteGuardSession`` with a single commit, so an
        intra-transaction reorder raises and rolls back, and every
        assertion here would still pass. An ``idle`` creator cannot
        witness the flip at all, and a production superseded
        predecessor is TERMINATED (the teardown writes
        ``InstanceStatus.TERMINATED`` directly —
        ``daemon/services/supersession_teardown.py:396``), so the
        terminal legs are the PRODUCTION shape: they assert the creator
        STAYS ``completed`` / ``terminated`` (NOT revived to
        ``running``).

        THE ``terminated`` SEED IS ALSO THE SHADOWING-ORDER PIN (the
        2026-12-19 front-door ruling): the public door now refuses a
        ``terminated`` creator — so if the door's TERMINATED check ran
        BEFORE the supersession answer, this leg would answer
        ``creator_instance_terminated`` instead of
        ``creator_instance_superseded``. The binding order is
        supersession FIRST (it wins), then terminated — the production
        shape (a superseded predecessor IS terminated) must still be
        refused as superseded.
        """
        app = public_surface
        creator = _seed_creator_with_status(app, status)
        _mark_superseded(app, creator)
        door = _build_door(app)

        from daemon.services.sidecar_message_lane import CreatorSignalRefused

        before = _counts(app, "door")

        with pytest.raises(CreatorSignalRefused) as excinfo:
            await door.enqueue_creator_signal(
                instance_id=creator,
                message="[live-view interactive] superseded creator",
                source="live-view-interactive",
                idempotency_key=f"qa-notify:doorprobe:superseded-{status}",
            )
        assert excinfo.value.reason == "creator_instance_superseded", excinfo.value
        assert excinfo.value.status == "superseded", excinfo.value
        after = _counts(app, "door")
        assert after == before, (
            f"a refusal MUST write NOTHING: before={before} after={after}"
        )
        assert after == {
            "job_queue_items": 0,
            "job_locks": 0,
            "message_queue": 0,
            "task": 0,
            "instance_ops_audit": 0,
        }, after
        assert _creator_status(app, creator) == status, (
            f"a superseded {status} creator must NOT be revived — the G1 "
            "fence must fire BEFORE the prelude's status flip"
        )

    async def test_the_door_cancels_the_phantom_task_on_a_dedup_hit(self, public_surface):
        """R1 (THE DOUBLE-DELIVERY GUARD) — the phantom Task is CANCELLED.

        The shared lane's prelude writes a SECOND (phantom) Task on a
        dedup hit; the compensation cancels it — but ONLY when the
        facade carries ``_task_repo``. Without it the phantom stays
        PENDING — a second delivery waiting to be claimed.
        """
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        door = _build_door(app)

        first = await door.enqueue_creator_signal(
            instance_id=creator,
            message="[live-view interactive] dedup probe",
            source="live-view-interactive",
            idempotency_key="qa-notify:doorprobe:dedup",
        )
        second = await door.enqueue_creator_signal(
            instance_id=creator,
            message="[live-view interactive] dedup probe (again)",
            source="live-view-interactive",
            idempotency_key="qa-notify:doorprobe:dedup",
        )
        assert second.job_id == first.job_id, (
            f"the dedup hit must return the SAME job: {first} vs {second}"
        )
        rows = _job_rows(app)
        assert len(rows) == 1, f"no second JobItem on a dedup hit: {rows}"
        tasks = _task_rows(app)
        assert len(tasks) == 2, (
            f"the prelude writes the phantom Task — it must be CANCELLED: {tasks}"
        )
        statuses = sorted(task[1] for task in tasks)
        assert statuses == ["cancelled", "pending"], (
            f"the phantom Task must be cancelled (never claimable): {tasks}"
        )
        # The phantom carries a DIFFERENT work_id (it is not the live row).
        live = [t for t in tasks if t[1] == "pending"]
        phantom = [t for t in tasks if t[1] == "cancelled"]
        assert live[0][2] == first.job_id, tasks
        assert phantom[0][2] != first.job_id, tasks


class TestTheFenceIsNotWidened:
    """THE GREP-PINS — the door opens EXACTLY one thing.

    The static half: neither the door module nor the sidecar modules
    reference a spawn path, a generic job create, or a claim-side
    collaborator. The contract half: the shim's PUBLIC attribute set and
    the public route set are UNCHANGED (R-EQUALITY).
    """

    _SIDECAR_MODULES = (
        "daemon/services/sidecar_message_lane.py",
        "daemon/standalone_public_lifespan.py",
    )

    @staticmethod
    def _read(rel: str) -> str:
        return (REPO_ROOT / rel).read_text(encoding="utf-8")

    def test_the_door_and_the_sidecar_modules_reference_no_spawn_path(self):
        """THE STATIC GREP-PIN — no spawn, no generic create, no claim side."""
        banned = (
            "spawn_instance",
            "spawn_instance_with_mcp",
            'job_type="task"',
            "job_type='task'",
            "job_queue_mgmt_service",
            "job_processor",
            "worker_pool",
            "WorkerPool",
        )
        for rel in self._SIDECAR_MODULES:
            text = self._read(rel)
            for name in banned:
                assert name not in text, (
                    f"{rel} references {name!r} — the public surface must "
                    "never reach a spawn path or a claim-side collaborator"
                )

    def test_the_shim_public_attribute_set_is_unchanged(self):
        """THE CONTRACT HALF — the door is a PRIVATE collaborator."""
        from daemon.standalone_public_lifespan import (
            BOARD_SERVICE_SHIM_ATTRIBUTE_SET,
        )

        assert BOARD_SERVICE_SHIM_ATTRIBUTE_SET == frozenset(
            {"board_service", "job_queue_service"}
        ), BOARD_SERVICE_SHIM_ATTRIBUTE_SET
        text = self._read("daemon/standalone_public_lifespan.py")
        # The door is stored under a PRIVATE name — it is not a public
        # attribute of the shim.
        assert "self._message_lane = message_lane" in text, (
            "the door must be a PRIVATE collaborator of the shim"
        )

    def test_the_public_route_set_is_unchanged(self):
        """R-EQUALITY — the door adds NO route (the drift detector's set)."""
        from daemon.standalone_public_app import (
            PUBLIC_INTERACTIVE_PATHS,
            PUBLIC_LIVE_VIEWS_PATHS,
        )

        assert PUBLIC_INTERACTIVE_PATHS == (
            "/views/public/interactive/{view_id}/state",
            "/views/public/interactive/{view_id}/answer",
            "/views/public/interactive/{view_id}/commit",
            "/views/public/interactive/{view_id}/notify",
            "/views/public/interactive/{view_id}/detail/{ordinal}",
            "/views/public/interactive/{view_id}/embed/{ordinal}/{embed_index}",
        ), PUBLIC_INTERACTIVE_PATHS
        assert len(PUBLIC_LIVE_VIEWS_PATHS) == 3, PUBLIC_LIVE_VIEWS_PATHS

    def test_the_public_allowlist_carries_no_new_service(self):
        """THE STARTED-SET CONTRACT — the door starts nothing."""
        from daemon.standalone_public_app import PUBLIC_ALLOWLIST

        assert "public_surface_message_lane" not in PUBLIC_ALLOWLIST
        assert "message_lane" not in PUBLIC_ALLOWLIST
        assert len(PUBLIC_ALLOWLIST) == 9, sorted(PUBLIC_ALLOWLIST)


def _http_client(app):
    """An ASGI client over the booted app (the lifespan already ran)."""
    import httpx

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://public.test"
    )


def _define_view_with_question(app, creator_instance_id: str, tag: str):
    """Create a real view + ONE required question; return (view_id, token, qid)."""
    service = app.state.live_view_interactive_service
    view_id, write_token = service.create_view(
        root_name="reports",
        rel_path=f"qa-notify-lane-{tag}.html",
        title="notify lane probe",
        creator_agent_id="developer",
        creator_instance_id=creator_instance_id,
    )
    question_ids = service.define_questions(
        view_id,
        [
            {
                "type": "single",
                "text": "Which layout should we ship?",
                "required": True,
                "options": ["Option A", "Option B"],
                "recommended": "Option A",
            }
        ],
    )
    return view_id, write_token, question_ids[0]


class TestTheGreenLeg:
    """THE GREEN LEG — the shipped door, end to end on the real boot.

    N>=10 notifies with DISTINCT answer-set hashes ⇒ N distinct
    idempotency keys ⇒ N message-lane signals. Each writes MessageQueue
    + Task + JobItem (``JobItem.job_id == Task.work_id``); MAIN's claim
    (``start_job``) succeeds; the terminal write (``complete_job``)
    releases the slot ⇒ ``job_locks == 0`` and NO Task-less JobItem
    survives. Run with the creator MID-TURN and IDLE.
    """

    async def _run_green(self, app, *, creator_status: str, mid_turn: bool):
        from daemon.repositories.task.models import Task, TaskStatus

        creator = _seed_creator_with_status(app, creator_status)
        if mid_turn:
            # The creator is mid-turn: its Instance row is ``running`` AND
            # a RUNNING Task row models the live turn (the worker pool's
            # busy gate reads the Task rows).
            with __import__("sqlmodel").Session(app.state.engine) as session:
                session.add(
                    Task(
                        task_type="process_message",
                        instance_id=creator,
                        status=TaskStatus.RUNNING.value,
                    )
                )
                session.commit()

        view_id, write_token, question_id = _define_view_with_question(
            app, creator, creator_status
        )
        headers = {"X-View-Write-Token": write_token}
        queue_service = app.state.job_queue_service
        notified = 0
        async with _http_client(app) as client:
            for index in range(10):
                # a DISTINCT answer set per notify ⇒ a distinct hash ⇒ a
                # distinct idempotency key (the dedup short-circuit never
                # fires).
                answer = await client.post(
                    f"/views/public/interactive/{view_id}/answer",
                    headers=headers,
                    json={
                        "question_id": question_id,
                        "value": {"mode": "custom", "text": f"answer {index}"},
                    },
                )
                assert answer.status_code == 200, answer.text
                notify = await client.post(
                    f"/views/public/interactive/{view_id}/notify",
                    headers=headers,
                    json={"message": "please check the answers"},
                )
                assert notify.status_code == 200, (
                    f"the notify must succeed: {notify.status_code} "
                    f"{notify.text}"
                )
                body = notify.json()
                assert body.get("creator_signal") == "queued", body
                # THE CREATOR'S INSTANCE ID IS NEVER IN THE BODY.
                assert "creator_instance_id" not in body, body
                job_id = body.get("job_id")
                assert job_id, body
                notified += 1
                # MAIN's claim + the terminal write (the claim side lives
                # in MAIN; the unit drives its primitives).
                started = await queue_service.start_job(job_id)
                assert started is not None, (
                    f"MAIN's claim must succeed for {job_id}"
                )
                await queue_service.complete_job(job_id)

        assert notified == 10, notified
        counts = _counts(app, "green")
        assert counts["job_locks"] == 0, (
            f"every slot must be released: {counts}"
        )
        assert counts["message_queue"] == 10, counts
        # the mid-turn leg seeds ONE extra Task row (the live turn's own
        # Task) — the ten SIGNAL tasks are the rest.
        assert counts["task"] == (11 if mid_turn else 10), counts
        rows = _job_rows(app)
        assert len(rows) == 10, rows
        assert all(r["task_id"] is not None for r in rows), (
            f"NO Task-less JobItem may survive: {rows}"
        )
        assert all(r["task_work_id"] == r["job_id"] for r in rows), rows
        assert all(r["admission_state"] == "done" for r in rows), (
            f"every JobItem must be FINALIZED: {rows}"
        )
        print(
            "[GREEN LEG status={status} mid_turn={mid_turn}] "
            "job_queue_items={job_queue_items} job_locks={job_locks} "
            "message_queue={message_queue} task={task} "
            "instance_ops_audit={instance_ops_audit}".format(
                status=creator_status, mid_turn=mid_turn, **counts
            )
        )
        return counts

    async def test_green_leg_the_door_shape_writes_the_task_and_releases_the_slot_idle(
        self, uncapped_surface
    ):
        """THE GREEN LEG — the creator is IDLE."""
        await self._run_green(uncapped_surface, creator_status="idle", mid_turn=False)

    async def test_green_leg_the_door_shape_writes_the_task_and_releases_the_slot_mid_turn(
        self, uncapped_surface
    ):
        """THE GREEN LEG — the creator is MID-TURN (running + a live Task)."""
        await self._run_green(
            uncapped_surface, creator_status="running", mid_turn=True
        )


class TestTheNotifyCap:
    """THE PER-VIEW NOTIFY CAP — the rolling window, counted from the lane's rows.

    The ledger is DERIVED: the notify-lane ``job_queue_items`` rows whose
    ``idempotency_key`` carries the view-scoped notify prefix. No new
    table, no migration.
    """

    async def test_the_cap_refuses_the_sixth_notify_with_nothing_written(
        self, public_surface
    ):
        """5 accepted, then 429 + Retry-After + ZERO rows written."""
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        view_id, write_token, question_id = _define_view_with_question(
            app, creator, "cap"
        )
        headers = {"X-View-Write-Token": write_token}
        async with _http_client(app) as client:
            accepted = 0
            for index in range(6):
                answer = await client.post(
                    f"/views/public/interactive/{view_id}/answer",
                    headers=headers,
                    json={
                        "question_id": question_id,
                        "value": {"mode": "custom", "text": f"answer {index}"},
                    },
                )
                assert answer.status_code == 200, answer.text
                notify = await client.post(
                    f"/views/public/interactive/{view_id}/notify",
                    headers=headers,
                    json={"message": "please check the answers"},
                )
                if notify.status_code == 200:
                    accepted += 1
                    assert notify.json().get("creator_signal") == "queued", (
                        notify.text
                    )
                    continue
                assert notify.status_code == 429, (
                    f"the sixth notify must be capped: {notify.status_code} "
                    f"{notify.text}"
                )
                body = notify.json()
                assert body.get("error") == "notify_rate_limited", body
                assert body.get("creator_signal") == "capped", body
                assert body.get("limit") == 5, body
                assert body.get("window_seconds") == 3600, body
                assert body.get("retry_after_seconds", 0) > 0, body
                assert "Retry-After" in notify.headers, dict(notify.headers)
                break
            assert accepted == 5, (
                f"exactly five notifies must be accepted: {accepted}"
            )
        # EXACTLY five signals were written — the capped one wrote NOTHING.
        counts = _counts(app, "cap")
        assert counts["job_queue_items"] == 5, counts
        assert counts["message_queue"] == 5, counts
        assert counts["task"] == 5, counts
        assert counts["job_locks"] == 0, counts
        print(
            "[CAP] job_queue_items=%(job_queue_items)d "
            "job_locks=%(job_locks)d message_queue=%(message_queue)d "
            "task=%(task)d" % counts
        )

    async def test_a_dedup_repeat_does_not_burn_cap_budget(self, public_surface):
        """THE ORDERING — the dedup short-circuit comes FIRST.

        A repeat with the SAME answer-set hash costs NOTHING and never
        burns budget: under a saturated cap it still answers the dedup
        result (200), NOT 429.
        """
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        view_id, write_token, question_id = _define_view_with_question(
            app, creator, "cap-dedup"
        )
        headers = {"X-View-Write-Token": write_token}
        async with _http_client(app) as client:
            for index in range(5):
                answer = await client.post(
                    f"/views/public/interactive/{view_id}/answer",
                    headers=headers,
                    json={
                        "question_id": question_id,
                        "value": {"mode": "custom", "text": f"answer {index}"},
                    },
                )
                assert answer.status_code == 200, answer.text
                notify = await client.post(
                    f"/views/public/interactive/{view_id}/notify",
                    headers=headers,
                    json={"message": "please check the answers"},
                )
                assert notify.status_code == 200, notify.text
            # the cap is now saturated (5 signals) — a REPEAT of the SAME
            # answer set must still answer the dedup result.
            repeat = await client.post(
                f"/views/public/interactive/{view_id}/notify",
                headers=headers,
                json={"message": "please check the answers"},
            )
            assert repeat.status_code == 200, (
                f"a dedup repeat must not be capped: {repeat.status_code} "
                f"{repeat.text}"
            )
            body = repeat.json()
            assert body.get("notified") is False, body
            assert body.get("reason") == "no_changes_since_last_notify", body
            assert body.get("creator_signal") == "queued", body
        counts = _counts(app, "cap-dedup")
        assert counts["job_queue_items"] == 5, counts
        assert counts["task"] == 5, counts

    async def test_the_cap_is_disabled_by_the_kill_switch(self, public_surface):
        """THE KILL-SWITCH — ``enabled=false`` disables the cap."""
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        service = app.state.live_view_interactive_service
        service._notify_cap = types.SimpleNamespace(
            enabled=False, max_per_hour=1, window_seconds=3600
        )
        view_id, write_token, question_id = _define_view_with_question(
            app, creator, "cap-off"
        )
        headers = {"X-View-Write-Token": write_token}
        async with _http_client(app) as client:
            for index in range(3):
                answer = await client.post(
                    f"/views/public/interactive/{view_id}/answer",
                    headers=headers,
                    json={
                        "question_id": question_id,
                        "value": {"mode": "custom", "text": f"answer {index}"},
                    },
                )
                assert answer.status_code == 200, answer.text
                notify = await client.post(
                    f"/views/public/interactive/{view_id}/notify",
                    headers=headers,
                    json={"message": "please check the answers"},
                )
                assert notify.status_code == 200, (
                    f"the cap is disabled: {notify.status_code} {notify.text}"
                )
        counts = _counts(app, "cap-off")
        assert counts["job_queue_items"] == 3, counts


class TestTheCreatorSignalVocabulary:
    """THE ``creator_signal`` VOCABULARY — the ruled set, and the never-emit pin.

    Q1 (the Emperor's ruling): the vocabulary is EXACTLY
    ``queued`` | ``consumed_mid_turn`` | ``refused:<reason>`` | ``capped``
    — no ``creator_state`` field, no other values.

    ``consumed_mid_turn`` is DOCUMENTED BUT UNREACHABLE from this lane
    (the mid-turn RAM FIFO lives in the MAIN's process — the notify lane
    is durable and delivers at the creator's NEXT turn start). THIS is
    the never-emit pin: the sidecar NEVER emits the value.
    """

    def test_the_vocabulary_is_exactly_the_ruled_set(self):
        from daemon.routers.live_view_interactive import (
            CREATOR_SIGNAL_CAPPED,
            CREATOR_SIGNAL_CONSUMED_MID_TURN,
            CREATOR_SIGNAL_QUEUED,
            CREATOR_SIGNAL_REFUSED_PREFIX,
        )

        assert CREATOR_SIGNAL_QUEUED == "queued"
        assert CREATOR_SIGNAL_CONSUMED_MID_TURN == "consumed_mid_turn"
        assert CREATOR_SIGNAL_CAPPED == "capped"
        assert CREATOR_SIGNAL_REFUSED_PREFIX == "refused:"

    async def test_the_sidecar_never_emits_consumed_mid_turn(self, public_surface):
        """THE NEVER-EMIT PIN — the value is unreachable from this lane."""
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        view_id, write_token, question_id = _define_view_with_question(
            app, creator, "vocab"
        )
        headers = {"X-View-Write-Token": write_token}
        async with _http_client(app) as client:
            answer = await client.post(
                f"/views/public/interactive/{view_id}/answer",
                headers=headers,
                json={
                    "question_id": question_id,
                    "value": {"mode": "custom", "text": "answer 0"},
                },
            )
            assert answer.status_code == 200, answer.text
            commit = await client.post(
                f"/views/public/interactive/{view_id}/commit",
                headers=headers,
                json={},
            )
            assert commit.status_code == 200, commit.text
            assert commit.json().get("creator_signal") == "queued", commit.text
            notify = await client.post(
                f"/views/public/interactive/{view_id}/notify",
                headers=headers,
                json={"message": "please check the answers"},
            )
            assert notify.status_code == 200, notify.text
            body = notify.json()
            assert body.get("creator_signal") == "queued", body



def _seed_custom_agent_row(db_path, agent_id: str) -> None:
    """Seed one DB-defined custom agent row BEFORE boot.

    The mirror in _build_sidecar_message_lane runs at lifespan startup and
    reads the custom_agent_configs table — so the row must exist before
    the app boots. Used by the positive availability test.
    """
    from daemon.repositories.custom_agent_configs.models import CustomAgentConfig
    from sqlalchemy import create_engine
    from sqlmodel import Session

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with Session(engine) as session:
            session.add(
                CustomAgentConfig(
                    agent_id=agent_id,
                    name="notify probe",
                    description="probe custom agent for the notify lane",
                )
            )
            session.commit()
    finally:
        engine.dispose()


@pytest.fixture
async def custom_agent_surface(scratch_root):
    """Boot the real public surface with one DB-defined custom agent.

    The custom_agent_configs row is seeded BEFORE boot so the mirror in
    _build_sidecar_message_lane runs against it. The notify cap ships at
    its default (5 per rolling hour per view).
    """
    import uuid as _uuid

    root = scratch_root / f"notify-lane-custom-{_uuid.uuid4().hex[:8]}"
    root.mkdir(parents=True, exist_ok=True)
    db_path = root / "instances.db"
    _provision_scratch_schema(db_path)
    _seed_custom_agent_row(db_path, "custom:notify-probe")  # sync
    from daemon import standalone_public_lifespan as lifespan_module
    from daemon.standalone_public_app import create_public_surface_app

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(
        "SYSTEM_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii")
    )
    monkeypatch.setattr(lifespan_module, "_resolve_install_dir", lambda: None)
    monkeypatch.setenv("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "0")
    monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
    # MA-9: off-Postgres fence.
    for _pg in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(_pg, raising=False)
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    try:
        cfg = _stub_config(
            db_path=str(db_path),
            notify_max_per_hour=5,
        )
        app = create_public_surface_app(cfg, data_dir=root)
        async with app.router.lifespan_context(app):
            assert app.state.engine.url.get_backend_name() == "sqlite", (
                app.state.engine.url
            )
            yield app
    finally:
        try:
            from daemon.registry import get_registry

            get_registry().clear_custom_agents()
        except Exception:  # noqa: BLE001
            pass
        monkeypatch.undo()


class TestTheDoorErrorBranches:
    """THE DOOR'S ERROR BRANCHES — MAJOR-1's two regression pins.

    (i) A non-resolving agent is refused BEFORE any row is written
        (pre-commit ⇒ ``refused:enqueue_failed``, zero rows).
    (ii) A post-commit failure (the shared prelude already committed
        MessageQueue + Task, then ``enqueue`` raises) is NOT reported
        as ``refused:*``: the Task is authoritative, so the door emits
        the queued-class signal and the router stamps
        ``last_notified_hash``. Decide by ROW REALITY, not by the
        exception alone.
    """

    async def test_the_door_refuses_a_non_resolving_agent_with_zero_rows(
        self, public_surface
    ):
        """MAJOR-1(a) — pre-commit refusal: typed, zero rows."""
        app = public_surface
        creator = _seed_creator_with_agent(
            app, "custom:does-not-exist", "idle"
        )
        door = _build_door(app)

        from daemon.services.sidecar_message_lane import CreatorSignalRefused

        with pytest.raises(CreatorSignalRefused) as excinfo:
            await door.enqueue_creator_signal(
                instance_id=creator,
                message="[live-view interactive] agent-not-found probe",
                source="live-view-interactive",
                idempotency_key="qa-notify:doorprobe:agent-not-found",
            )
        assert excinfo.value.reason == "creator_agent_not_found", excinfo.value
        assert excinfo.value.status == "agent_not_found", excinfo.value
        counts = _counts(app, "door")
        assert counts == {
            "job_queue_items": 0,
            "job_locks": 0,
            "message_queue": 0,
            "task": 0,
            "instance_ops_audit": 0,
        }, counts

    async def test_the_door_reports_queued_on_a_post_commit_failure(
        self, public_surface
    ):
        """MAJOR-1(b) — post-commit failure ⇒ queued-class signal + rows."""
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        door = _build_door(app)

        # Simulate a post-commit failure: the shared prelude has already
        # committed MessageQueue + Task before enqueue runs. Monkeypatch
        # the queue service's enqueue to raise AFTER the prelude.
        original_enqueue = app.state.job_queue_service.enqueue

        async def _raising_enqueue(**kwargs):
            raise ValueError("Agent not found: developer")

        app.state.job_queue_service.enqueue = _raising_enqueue

        result = await door.enqueue_creator_signal(
            instance_id=creator,
            message="[live-view interactive] post-commit probe",
            source="live-view-interactive",
            idempotency_key="qa-notify:doorprobe:post-commit",
        )
        # The signal is NOT reported as refused — the rows are
        # authoritative.
        assert getattr(result, "creator_signal", None) == "queued", result
        assert getattr(result, "rows_committed", False) is True, result
        counts = _counts(app, "door")
        assert counts["message_queue"] == 1, counts
        assert counts["task"] == 1, counts
        assert counts["job_queue_items"] == 0, counts
        # the Task is claimable (PENDING)
        tasks = _task_rows(app)
        assert len(tasks) == 1, tasks
        assert tasks[0][1] == "pending", tasks

        # restore
        app.state.job_queue_service.enqueue = original_enqueue

    async def test_the_door_resolves_a_db_defined_custom_agent(
        self, custom_agent_surface
    ):
        """MAJOR-1(a) availability half — a DB-defined custom agent resolves.

        The mirror in _build_sidecar_message_lane runs at boot and registers
        the custom row into the global registry; the door's pre-validation
        must therefore RESOLVE the agent and enqueue normally (NOT refuse
        with creator_agent_not_found). This is the runtime proof that the
        mirror's import path is correct — a read-only diff review cannot see
        a runtime import failure hidden behind a non-fatal except.
        """
        app = custom_agent_surface

        from daemon.registry import get_registry

        registry = get_registry()
        # The mirror's runtime proof: the registry RESOLVES the DB-defined
        # agent. This single assertion is what proves the mirror ran.
        meta = registry.get_resolved("custom:notify-probe")
        assert meta is not None, (
            "the mirror did not register the DB-defined custom agent — "
            "the import path or the discovery call is broken"
        )
        assert meta.id == "custom:notify-probe", meta

        creator = _seed_creator_with_agent(
            app, "custom:notify-probe", "idle"
        )
        door = _build_door(app)

        result = await door.enqueue_creator_signal(
            instance_id=creator,
            message="[live-view interactive] custom-agent probe",
            source="live-view-interactive",
            idempotency_key="qa-notify:doorprobe:custom-agent",
        )
        assert getattr(result, "creator_signal", None) == "queued", result
        counts = _counts(app, "custom-agent")
        assert counts == {
            "job_queue_items": 1,
            "job_locks": 0,
            "message_queue": 1,
            "task": 1,
            "instance_ops_audit": 0,
        }, counts
        tasks = _task_rows(app)
        assert len(tasks) == 1, tasks
        assert tasks[0][1] == "pending", tasks
        job_rows = _job_rows(app)
        assert len(job_rows) == 1, job_rows
        assert job_rows[0]["job_id"] == tasks[0][2], (job_rows, tasks)

    async def test_the_door_never_reports_queued_when_the_lane_result_is_not_queued(
        self, public_surface
    ):
        """(iii) A non-queued lane result is adjudicated by ROW REALITY.

        The shared lane can return with a Task but without a claimable
        signal: ``not_queued_reason`` is the deferred-pause marker (the
        Task was SKIPPED) or a task_id read-back failure (the Task row
        EXISTS). The door decides by ROW REALITY, never by the reason
        token:

        * Task row committed ⇒ queued-class; the ROUTER stamps
          ``last_notified_hash`` and answers ``notified: true`` with the
          PERSISTED hash.
        * no Task row ⇒ ``refused:enqueue_failed``; the router answers
          503 and never claims ``notified: true`` nor echoes a hash.
        """
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        view_id, write_token, question_id = _define_view_with_question(
            app, creator, "not-queued"
        )
        headers = {"X-View-Write-Token": write_token}

        from sqlmodel import Session

        from daemon.repositories.task.models import Task
        from daemon.services.instance_messaging import InstanceMessagingService
        from daemon.services.messaging_types import AsyncMessageResult

        original_enqueue = InstanceMessagingService.enqueue_message_job

        def _not_queued(reason, *, write_task: bool):
            """A lane result with a reason; ``write_task`` models the row.

            ``task_id_refresh_failed`` means the commit SUCCEEDED and only
            the id read-back failed ⇒ the Task row exists. The
            ``deferred_pause_marker`` means the Task was SKIPPED ⇒ it
            does not.
            """

            async def _fake(self, *args, **kwargs):
                work_id = kwargs.get("work_id")
                if write_task:
                    with Session(app.state.engine) as session:
                        session.add(
                            Task(
                                task_type="process_message",
                                instance_id=creator,
                                status="pending",
                                work_id=work_id,
                            )
                        )
                        session.commit()
                return AsyncMessageResult(
                    message_id="m-not-queued",
                    instance_id=creator,
                    status="queued",
                    job_id=work_id,
                    queued=False,
                    not_queued_reason=reason,
                )

            return _fake

        service = app.state.live_view_interactive_service
        mark_calls: list[str] = []
        original_mark = service.mark_notified

        def _recording_mark(view_id_arg, **kwargs):
            mark_calls.append(kwargs.get("last_notified_hash"))
            return original_mark(view_id_arg, **kwargs)

        service.mark_notified = _recording_mark
        try:
            # ── the DOOR-DIRECT leg: the Task EXISTS (the refresh failure
            # is a post-commit defect) ⇒ queued-class, never refused.
            InstanceMessagingService.enqueue_message_job = _not_queued(
                "task_id_refresh_failed", write_task=True
            )
            door = _build_door(app)
            door_result = await door.enqueue_creator_signal(
                instance_id=creator,
                message="[live-view interactive] not-queued probe",
                source="live-view-interactive",
                idempotency_key="qa-notify:doorprobe:not-queued",
            )
            assert door_result.creator_signal == "queued", door_result
            assert door_result.rows_committed is True, door_result
            assert (
                door_result.not_queued_reason == "task_id_refresh_failed"
            ), door_result

            # ── the ROUTER leg 1: the Task was SKIPPED (the marker) ⇒ the
            # body is a 503 refusal: no ``notified: true``, no hash echo,
            # no dedup stamp burned.
            InstanceMessagingService.enqueue_message_job = _not_queued(
                "deferred_pause_marker", write_task=False
            )
            async with _http_client(app) as client:
                answer = await client.post(
                    f"/views/public/interactive/{view_id}/answer",
                    headers=headers,
                    json={
                        "question_id": question_id,
                        "value": {"mode": "custom", "text": "answer 0"},
                    },
                )
                assert answer.status_code == 200, answer.text
                notify = await client.post(
                    f"/views/public/interactive/{view_id}/notify",
                    headers=headers,
                    json={"message": "please check the answers"},
                )
            assert notify.status_code == 503, notify.text
            body = notify.json()
            assert body.get("creator_signal") == "refused:enqueue_failed", body
            assert body.get("creator_signal") != "queued", body
            assert body.get("error") == "enqueue_failed", body
            assert "notified" not in body, body
            assert "last_notified_hash" not in body, body
            # THE GATE: mark_notified was never called for the non-queued
            # signal, and the view's dedup stamp is still empty.
            assert mark_calls == [], mark_calls
            state = service.read_state(view_id)
            assert state.get("last_notified_hash") is None, state.get(
                "last_notified_hash"
            )

            # ── the ROUTER leg 2: the Task EXISTS ⇒ 200, ``notified`` true
            # and the PERSISTED hash echoed (a repeat cannot duplicate).
            InstanceMessagingService.enqueue_message_job = _not_queued(
                "task_id_refresh_failed", write_task=True
            )
            async with _http_client(app) as client:
                notify2 = await client.post(
                    f"/views/public/interactive/{view_id}/notify",
                    headers=headers,
                    json={"message": "please check the answers"},
                )
            assert notify2.status_code == 200, notify2.text
            body2 = notify2.json()
            assert body2.get("notified") is True, body2
            assert body2.get("creator_signal") == "queued", body2
            persisted = service.read_state(view_id).get("last_notified_hash")
            assert persisted is not None, body2
            assert body2.get("last_notified_hash") == persisted, body2
            assert mark_calls == [persisted], (mark_calls, persisted)
        finally:
            InstanceMessagingService.enqueue_message_job = original_enqueue
            service.mark_notified = original_mark

    async def test_the_door_refuses_an_exception_with_no_committed_row(
        self, public_surface
    ):
        """MAJOR-1: an exception with NO committed Task row is a REFUSAL.

        The prelude itself failed (nothing was written) ⇒ row reality is
        False ⇒ the typed refusal. This pins the False arm: an
        always-True row-reality read would report a delivery that never
        happened.
        """
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        door = _build_door(app)

        from daemon.services.instance_messaging import InstanceMessagingService
        from daemon.services.sidecar_message_lane import CreatorSignalRefused

        original_prepare = InstanceMessagingService._prepare_enqueued_message

        def _raising_prepare(*args, **kwargs):
            raise RuntimeError("prelude exploded before any row")

        InstanceMessagingService._prepare_enqueued_message = _raising_prepare
        try:
            with pytest.raises(CreatorSignalRefused) as excinfo:
                await door.enqueue_creator_signal(
                    instance_id=creator,
                    message="[live-view interactive] no-row probe",
                    source="live-view-interactive",
                    idempotency_key="qa-notify:doorprobe:no-row",
                )
            assert excinfo.value.reason == "enqueue_failed", excinfo.value
            assert excinfo.value.status == "unknown", excinfo.value
            counts = _counts(app, "no-row")
            assert counts["task"] == 0, counts
            assert counts["message_queue"] == 0, counts
        finally:
            InstanceMessagingService._prepare_enqueued_message = (
                original_prepare
            )

    async def test_the_door_reports_unknown_when_the_row_read_fails(
        self, public_surface
    ):
        """MINOR: a failing row-reality read is UNKNOWN, never a guess.

        ``_rows_committed`` failing on its own read must not collapse into
        a confident refusal (nor a delivery claim): the door raises the
        typed ``signal_state_unknown`` refusal and the router answers an
        honest 503.
        """
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        door = _build_door(app)

        import daemon.services.sidecar_message_lane as _lane
        from daemon.services.sidecar_message_lane import CreatorSignalRefused

        original_rows_committed = _lane._rows_committed

        # A read failure INSIDE _rows_committed is its own None arm
        # (pinned directly: a broken engine must not answer False).
        class _BrokenEngine:
            def connect(self):
                raise RuntimeError("db hiccup on the read-back")

        assert _lane._rows_committed(_BrokenEngine(), work_id="w") is None

        def _unknown_rows_committed(*args, **kwargs):
            return None

        _lane._rows_committed = _unknown_rows_committed

        original_enqueue = app.state.job_queue_service.enqueue

        async def _raising_enqueue(**kwargs):
            # The Task IS committed before enqueue raises (the prelude ran)
            # but the read-back is broken ⇒ UNKNOWN, not refused.
            raise ValueError("Agent not found: developer")

        app.state.job_queue_service.enqueue = _raising_enqueue
        try:
            with pytest.raises(CreatorSignalRefused) as excinfo:
                await door.enqueue_creator_signal(
                    instance_id=creator,
                    message="[live-view interactive] unknown probe",
                    source="live-view-interactive",
                    idempotency_key="qa-notify:doorprobe:unknown",
                )
            assert excinfo.value.reason == "signal_state_unknown", excinfo.value
        finally:
            _lane._rows_committed = original_rows_committed
            app.state.job_queue_service.enqueue = original_enqueue


class TestTheCappedCommit:
    """THE CAPPED /commit AUTO-SIGNAL — the signal is SKIPPED, the commit stays durable."""

    async def test_a_capped_notify_skips_the_commit_auto_signal(self, public_surface):
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        view_id, write_token, question_id = _define_view_with_question(
            app, creator, "capped-commit"
        )
        headers = {"X-View-Write-Token": write_token}
        async with _http_client(app) as client:
            # saturate the cap (5)
            for index in range(5):
                a = await client.post(
                    f"/views/public/interactive/{view_id}/answer",
                    headers=headers,
                    json={
                        "question_id": question_id,
                        "value": {"mode": "custom", "text": f"answer {index}"},
                    },
                )
                assert a.status_code == 200, a.text
                n = await client.post(
                    f"/views/public/interactive/{view_id}/notify",
                    headers=headers,
                    json={"message": "please check the answers"},
                )
                assert n.status_code == 200, n.text
            # a NEW commit (a new answer set) — the auto-signal is capped
            a = await client.post(
                f"/views/public/interactive/{view_id}/answer",
                headers=headers,
                json={
                    "question_id": question_id,
                    "value": {"mode": "custom", "text": "answer 5"},
                },
            )
            assert a.status_code == 200, a.text
            commit = await client.post(
                f"/views/public/interactive/{view_id}/commit",
                headers=headers,
                json={},
            )
            assert commit.status_code == 200, commit.text
            body = commit.json()
            assert body.get("creator_signal") == "capped", body
            assert body.get("job_id") is None, body
        counts = _counts(app, "capped-commit")
        # the commit's auto-signal wrote NOTHING on the message lane
        assert counts["job_queue_items"] == 5, counts
        assert counts["task"] == 5, counts


class TestTheCapReadFailureFailsOpen:
    """THE CAP READ FAILS OPEN — the notify succeeds + reason 'cap_read_failed'."""

    async def test_the_cap_read_failure_fails_open(self, public_surface):
        app = public_surface
        creator = _seed_creator_with_status(app, "idle")
        view_id, write_token, question_id = _define_view_with_question(
            app, creator, "cap-read-fail"
        )
        headers = {"X-View-Write-Token": write_token}
        service = app.state.live_view_interactive_service
        # make the cap's count query raise
        import daemon.services.live_view_notify_cap as _cap

        _cap_calls = {"n": 0}
        _original = _cap.count_notify_signals_in_window

        def _raising(*a, **k):
            _cap_calls["n"] += 1
            raise RuntimeError("db hiccup")

        _cap.count_notify_signals_in_window = _raising
        try:
            async with _http_client(app) as client:
                answer = await client.post(
                    f"/views/public/interactive/{view_id}/answer",
                    headers=headers,
                    json={
                        "question_id": question_id,
                        "value": {"mode": "custom", "text": "answer 0"},
                    },
                )
                assert answer.status_code == 200, answer.text
                notify = await client.post(
                    f"/views/public/interactive/{view_id}/notify",
                    headers=headers,
                    json={"message": "please check the answers"},
                )
                assert notify.status_code == 200, notify.text
                body = notify.json()
                assert body.get("creator_signal") == "queued", body
                assert _cap_calls["n"] >= 1, "cap patch never took effect"
            counts = _counts(app, "cap-read-fail")
            assert counts["job_queue_items"] == 1, counts
        finally:
            _cap.count_notify_signals_in_window = _original


class TestTheTerminalStatuses:
    """THE THREE REVIVED TERMINAL STATUSES — each REVIVED (full delegation).

    The shared prelude's ``is_terminal_revival`` branch revives
    ``completed`` / ``error`` / ``failed``, at FE-router parity. Each
    leg: enqueue succeeds, the lane rows are written, and the creator
    flips to ``running``.

    ``terminated`` is NOT in that set: the 2026-12-19 front-door ruling
    refuses it at the public door (a DELIBERATE act — its own slug
    ``creator_instance_terminated``), because an anonymous viewer's
    button must not undo a termination; its revival requires a human
    (an FE message or ``instance_reclaim``). The dedicated refusal leg
    below pins that.
    """

    @pytest.mark.parametrize("status", ["completed", "error", "failed"])
    async def test_the_door_revives_each_terminal_status(self, public_surface, status):
        app = public_surface
        creator = _seed_creator_with_status(app, status)
        door = _build_door(app)

        result = await door.enqueue_creator_signal(
            instance_id=creator,
            message="[live-view interactive] terminal probe",
            source="live-view-interactive",
            idempotency_key=f"qa-notify:doorprobe:terminal-{status}",
        )
        assert result.job_id, result
        assert result.creator_signal == "queued", result
        counts = _counts(app, f"terminal-{status}")
        assert counts["job_queue_items"] == 1, counts
        assert counts["task"] == 1, counts
        assert counts["message_queue"] == 1, counts
        assert _creator_status(app, creator) == "running", (
            f"a {status} creator must be revived to running"
        )

    async def test_the_door_refuses_a_terminated_creator_with_zero_rows(
        self, public_surface, monkeypatch
    ):
        """THE TERMINATED REFUSAL (the 2026-12-19 front-door ruling).

        Termination is a DELIBERATE act (an audited fleet-surgery lane
        or an operator) — an anonymous viewer's button must not undo it.
        The public door therefore REFUSES a ``terminated`` creator with
        its OWN slug (``creator_instance_terminated``, status
        ``terminated``) and ZERO rows; the creator stays ``terminated``
        (never revived) and the shared lane is NEVER reached.

        The ORDERING is what keeps the superseded leg honest: the
        supersession answer is decided FIRST, so a superseded
        predecessor (which production writes TERMINATED) is still
        refused as superseded — see
        ``test_the_door_refuses_a_superseded_creator_without_reviving_it``.
        """
        app = public_surface
        creator = _seed_creator_with_status(app, "terminated")
        door = _build_door(app)

        from daemon.services.sidecar_message_lane import CreatorSignalRefused

        # The shared lane must NEVER be reached: the door refuses BEFORE
        # delegation. The door imports the service LAZILY inside the
        # method, so patching the CLASS method catches the call.
        from daemon.services import instance_messaging as _im

        shared_calls: list[dict] = []

        async def _never_called(self, **kwargs):
            shared_calls.append(kwargs)
            raise AssertionError(
                "the shared lane MUST NOT be reached for a terminated "
                "creator — the door refuses BEFORE delegation"
            )

        monkeypatch.setattr(
            _im.InstanceMessagingService,
            "enqueue_message_job",
            _never_called,
        )

        before = _counts(app, "terminated-refusal")

        with pytest.raises(CreatorSignalRefused) as excinfo:
            await door.enqueue_creator_signal(
                instance_id=creator,
                message="[live-view interactive] terminated creator",
                source="live-view-interactive",
                idempotency_key="qa-notify:doorprobe:terminated",
            )
        assert excinfo.value.reason == "creator_instance_terminated", excinfo.value
        assert excinfo.value.status == "terminated", excinfo.value

        after = _counts(app, "terminated-refusal")
        assert after == before, (
            f"a refusal MUST write NOTHING: before={before} after={after}"
        )
        assert after == {
            "job_queue_items": 0,
            "job_locks": 0,
            "message_queue": 0,
            "task": 0,
            "instance_ops_audit": 0,
        }, after
        assert _creator_status(app, creator) == "terminated", (
            "a terminated creator must NOT be revived by the public door"
        )
        assert not shared_calls, (
            f"the shared lane must not be reached at all: {shared_calls}"
        )
