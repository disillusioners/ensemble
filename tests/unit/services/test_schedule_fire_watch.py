"""Discriminating pins for the **sched-fire-watch** commission.

The commission makes the CREATOR instance of a fired schedule a WATCHER of the
TERMINAL event of the job that fire creates — so the creator receives the same
``[JOB_EVENT]`` a ``job_create(..., watch=True)`` caller receives, INCLUDING
when the creator is idle/terminal at fire time (the Emperor's words,
2026-12-02: *"you should received event for task scheduled and watched for job
event too"*).

The pins below are the commission's ACCEPTANCE FRAME — the five REQUIRED pins
(§3 behaviour matrix / §4 test plan of
``.agents/shared/planning/sched-fire-watch/``) plus the two contract pins the
brief names:

  (a) a fire with a creator in scope mode (``new_instance``) arms EXACTLY ONE
      ``job_watchers`` row for (the fire's work id, the creator); the
      ``reuse_instance`` (self-alarm) case arms NOTHING.
  (b) TWO fires of ONE recurring schedule arm TWO rows with TWO DISTINCT work
      ids (delta-arm — no row reuse).
  (c) a schedule with NO ``creator_instance_id`` (the REST shape) arms NOTHING.
  (d) BEHAVIOURAL — not a row check: when the watched work reaches terminal the
      creator instance actually RECEIVES the ``[JOB_EVENT]`` message AND a
      COMPLETED creator is REVIVED to RUNNING. The assertions are on the
      DELIVERED message and the creator's STATUS, never on the row alone: an
      UNCLAIMED ``job_watchers`` row + zero delivered ``[JOB_EVENT]`` rows +
      zero ``work_notifier`` log lines is the signature of the notify chain
      NOT being live (incident ``cde5017f``) — the row check alone cannot see
      that class.
  (e) REGRESSION net: the fire's delivery to the TARGET instance is unchanged
      (same target instance, same message, same source) — the watch adds no
      wake and moves no wake.

  * CAP EQUALITY: ``schedule_fire_watch.SYSTEM_WATCH_CAP`` ==
    ``daemon.tools.job_queue.MAX_WATCHES_PER_INSTANCE`` (the two constants
    must never drift).
  * ID PASSTHROUGH: ``enqueue_message_job(..., work_id=X)`` puts X VERBATIM on
    BOTH ``Task.work_id`` and ``JobItem.job_id``; the DEFAULT (no ``work_id``)
    still mints a fresh uuid4.

IMPLEMENTATION TARGETS (NOT merged at this freeze — the pins are RED until the
siblings land, which is the EXPECTED RED, not a defect of this file):

  * commission module 1 → ``daemon/services/instance_messaging.py`` +
    ``daemon/manager.py`` (``enqueue_message_job(..., work_id=...)``),
  * commission module 2 → ``daemon/services/schedule_fire_watch.py`` (NEW:
    ``SYSTEM_WATCH_CAP`` / ``arm_creator_watch`` / ``repoint_creator_watch``),
  * commission module 3 → ``daemon/sources/adapters/scheduler.py``
    (``_route_via_job_queue`` — the arming call site).

FENCE STATE — HERMETIC. No PostgreSQL, no live DB, no daemon, no prod contact:
every pin runs against a file-backed SQLite database under ``tmp_path`` (NULL
pool + WAL — NOT ``:memory:``/StaticPool, whose single shared connection
trips the documented cross-thread lost-write hazard) and the real
``JobWatcherRepository`` / ``WorkResolverService`` / ``JobQueueService`` /
``InstanceMessagingService`` code paths. Nothing is written outside ``tmp_path``.

MUTATION DISCIPLINE: every pin must FAIL when its behaviour is removed. The
negative pins are written as CONTRASTS (the same fire WITH a creator vs the
same fire WITHOUT one) precisely so that "the arming never happens" is RED
rather than vacuously green.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import Session, select

import daemon.repositories.instance.models  # noqa: F401  (register the tables)
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401
from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.job_queue.models import JobItem
from daemon.repositories.job_queue.watcher_models import (
    ALL_TERMINAL_STATES,
    JobWatcher,
)
from daemon.repositories.job_queue.watcher_repository import JobWatcherRepository
from daemon.repositories.message_queue.models import MessageQueue
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services.work_notifier import notify_work_watchers
from daemon.sources.adapters.scheduler import SchedulerAdapter
from tests.conftest import make_config


# ── Fixtures / ids ────────────────────────────────────────────────────────────

CREATOR = "creator-inst-0000-0000-0000000000c1"
RECIPIENT = "recipient-inst-0000-0000-00000000e1"
TARGET = "target-inst-0000-0000-0000000000b1"
FIRE_MESSAGE = "the scheduled body"


@pytest.fixture
def sfw_engine(tmp_path) -> Engine:
    """File-backed SQLite (tmp_path) + NullPool + WAL pragmas.

    NOT ``:memory:``/StaticPool: the notify chain, the watcher repository and
    the messaging service all hop through ``asyncio.to_thread`` (worker
    threads). A single shared connection trips the documented cross-thread
    lost-write hazard (house lesson — the same recipe as
    ``tests/integration/test_job_driven_enqueue_work_id_facade.py``).
    """
    eng = create_engine(
        f"sqlite:///{tmp_path}/sched_fire_watch.db",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )

    @event.listens_for(eng, "connect")
    def _enable_pragmas(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()

    from sqlmodel import SQLModel

    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture
def watcher_repo(sfw_engine) -> JobWatcherRepository:
    """The REAL watcher repository (the arming writes through it)."""
    return JobWatcherRepository(sfw_engine)


@pytest.fixture
def sfw_instances(sfw_engine) -> dict[str, str]:
    """Seed the ``instances`` rows the watcher rows reference.

    ``job_watchers.instance_id`` KEEPS its FK to ``instances.instance_id``
    (only the ``job_id`` FK was removed — see ``watcher_models.py``), so the
    arming can only write a row for a creator that HAS an instance row. A
    creator without a row would make the arming fail open (armed=False) — the
    pins therefore seed the rows, exactly as production does (a creator is an
    instance).
    """
    for instance_id in (CREATOR, RECIPIENT, TARGET):
        _seed_instance(
            sfw_engine, instance_id=instance_id, project_id="test-project"
        )
    return {"creator": CREATOR, "recipient": RECIPIENT, "target": TARGET}


# ── Helpers ───────────────────────────────────────────────────────────────────


def _sfw_module():
    """Import the commission's module-2 service (the arming API under test).

    The import is FUNCTION-LOCAL ON PURPOSE. A module-level import would turn
    the WHOLE file into a collection error on a tree where the sibling has not
    landed, which would hide pin (e) — the stay-GREEN regression net that MUST
    be green on BOTH the pre-merge and the post-merge tree. Function-local
    keeps the failure PER-PIN and loud: the ``ImportError`` propagates and the
    node FAILS. It NEVER skips — a skip would be a vacuous green.
    """
    from daemon.services import schedule_fire_watch

    return schedule_fire_watch


def _all_watch_rows(repo: JobWatcherRepository) -> list[JobWatcher]:
    """Every ``job_watchers`` row, in insertion order (the whole table)."""
    with Session(repo.engine) as session:
        return list(session.exec(select(JobWatcher)))


def _seed_instance(
    engine: Engine,
    *,
    instance_id: str,
    project_id: str,
    status: str = InstanceStatus.RUNNING.value,
) -> None:
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id="developer",
                agent_dir="/agents/developer",
                project_id=project_id,
                status=status,
                version=1,
                instance_metadata={},
            )
        )
        session.commit()


def _instance_status(engine: Engine, instance_id: str) -> str | None:
    with Session(engine) as session:
        row = session.get(Instance, instance_id)
        return None if row is None else row.status


def _seed_task(
    engine: Engine,
    *,
    work_id: str,
    instance_id: str,
    status: str = TaskStatus.COMPLETED.value,
) -> None:
    with Session(engine) as session:
        session.add(
            Task(
                work_id=work_id,
                task_type="process_message",
                instance_id=instance_id,
                status=status,
                created_at=datetime.now(timezone.utc),
            )
        )
        session.commit()


def _message_rows(engine: Engine, instance_id: str) -> list[MessageQueue]:
    with Session(engine) as session:
        return list(
            session.exec(
                select(MessageQueue).where(MessageQueue.instance_id == instance_id)
            )
        )


class _FakeInstanceRepository:
    """Read-only instance lookup for the manager double."""

    def __init__(self, statuses: dict[str, str]):
        self._statuses = dict(statuses)

    def get(self, instance_id: str):
        status = self._statuses.get(instance_id)
        if status is None:
            return None
        return SimpleNamespace(instance_id=instance_id, status=status)


class _FakeManager:
    """The manager double the arming contract and the fire call-site meet at.

    * ``_watcher_repo`` — the REAL :class:`JobWatcherRepository`, so every pin
      asserts on REAL rows in a REAL database (never on a mock's call log).
    * ``enqueue_message_job`` — an ``AsyncMock`` recording the kwargs. The
      returned ``job_id`` ECHOES the caller's ``work_id`` kwarg when one was
      supplied (the production contract: ``AsyncMessageResult.job_id`` ==
      ``Task.work_id``) and mints a fresh uuid4 when it was not — so a call
      site that forgets to pass the armed work id is immediately visible.
    """

    def __init__(
        self,
        *,
        watcher_repo: JobWatcherRepository,
        recipient_id: str = RECIPIENT,
        creator_status: str = InstanceStatus.COMPLETED.value,
    ):
        self._watcher_repo = watcher_repo
        self._instance_repository = _FakeInstanceRepository(
            {CREATOR: creator_status}
        )
        # The mapper's "is the mapped instance still alive?" fast path.
        self.instances: dict[str, object] = {}
        self.enqueue_calls: list[dict] = []
        self.spawn_instance_with_mcp = AsyncMock(return_value=recipient_id)
        self.enqueue_message_job = AsyncMock(side_effect=self._record_enqueue)

    async def _record_enqueue(self, *args, **kwargs):
        self.enqueue_calls.append(dict(kwargs))
        work_id = kwargs.get("work_id")
        return SimpleNamespace(
            job_id=work_id or str(uuid.uuid4()),
            message_id=str(uuid.uuid4()),
            instance_id=kwargs.get("instance_id"),
            status="queued",
        )

    def scheduler_calls(self) -> list[dict]:
        """The FIRE's own deliveries (source == ``scheduler``).

        The pre-existing schedule-fire-NOTICE lane delivers on its own source
        (``system:schedule_fire_notify``) and is NOT part of the fire's
        delivery — filtering by source keeps the pins on the fire's own wake.
        """
        return [c for c in self.enqueue_calls if c.get("source") == "scheduler"]


def _source_repo_double(mapping_instance_id: str | None = None) -> MagicMock:
    """A source-repository double for the scheduler adapter.

    ``get_instance_mapping`` returns ``None`` (mapping-miss → the mapper
    spawns a fresh instance — the ``new_instance`` shape) or a mapping row
    pointing at ``mapping_instance_id`` (the ``reuse_instance`` shape).
    """
    repo = MagicMock()
    if mapping_instance_id is None:
        repo.get_instance_mapping = MagicMock(return_value=None)
    else:
        repo.get_instance_mapping = MagicMock(
            return_value=SimpleNamespace(
                mapping_id="mapping-1",
                source_id="sfw-pin",
                external_user_id="sfw-pin",
                agent_instance_id=mapping_instance_id,
                agent_id="developer",
                agent_dir="/agents/developer",
                mapping_metadata={},
                last_message_at=None,
                created_at=None,
            )
        )
    return repo


async def _fire(
    manager: _FakeManager,
    *,
    creator: str | None,
    instance_mode: str = "new_instance",
    mapping_instance_id: str | None = None,
    source_id: str = "sfw-pin",
) -> _FakeManager:
    """Drive ONE real fire through the real scheduler adapter.

    ``SchedulerAdapter._emit_scheduled_message`` is the production fire entry
    point; the adapter is REAL (only the manager and the source repository are
    doubles). Returns the manager so the caller can inspect the deliveries.
    """
    config_body: dict = {
        "interval_seconds": 3600,
        "project_id": "test-project",
        "agent": "./agents/developer",
        "message": FIRE_MESSAGE,
        "instance_mode": instance_mode,
    }
    if creator is not None:
        # The creator capture key (D1) — persisted in the schedule's config
        # JSON by the scheduling service; REST-created rows carry NO key.
        config_body["creator_instance_id"] = creator

    adapter = SchedulerAdapter(
        make_config(source_id, config_body),
        AsyncMock(),
        None,
        source_repo=_source_repo_double(mapping_instance_id),
        manager=manager,
    )
    await adapter.start()
    try:
        await adapter._emit_scheduled_message()
    finally:
        await adapter.stop()
    return manager


# ── (a) the arming: one row for the creator, nothing for the self-alarm ─────


class TestScheduleFireWatchArming:
    """The module-2 arming API (``arm_creator_watch``) against REAL rows."""

    async def test_pin_a_new_instance_fire_arms_exactly_one_row_for_the_creator(
        self, watcher_repo, sfw_instances
    ):
        """(a) A ``new_instance`` fire with a creator arms EXACTLY ONE row.

        The row is keyed on (the fire's work id, the creator) and subscribes
        to the TERMINAL event set only (D3) — not the ``job_create`` default
        (which also carries ``in_progress`` + the four mid-flight QA events).
        """
        sfw = _sfw_module()
        manager = _FakeManager(watcher_repo=watcher_repo)

        arming = await sfw.arm_creator_watch(
            manager,
            schedule_config={"creator_instance_id": CREATOR},
            recipient_instance_id=RECIPIENT,
        )

        assert arming.armed is True, (
            f"the creator must be armed for a new_instance fire; "
            f"reason={arming.reason!r}"
        )
        assert arming.creator_instance_id == CREATOR
        assert arming.job_id, "an armed watch MUST carry the work id to watch"
        assert uuid.UUID(arming.job_id).version == 4, (
            "the armed work id must be a fresh uuid4"
        )

        rows = _all_watch_rows(watcher_repo)
        assert len(rows) == 1, f"EXACTLY ONE watch row expected, got {len(rows)}"
        assert rows[0].job_id == arming.job_id
        assert rows[0].instance_id == CREATOR
        assert list(rows[0].watch_events) == list(ALL_TERMINAL_STATES), (
            "the watch subscribes to the TERMINAL event set only (D3)"
        )

    async def test_pin_a_reuse_instance_self_alarm_arms_nothing(
        self, watcher_repo, sfw_instances
    ):
        """(a, negative half) The ``reuse_instance`` self-alarm arms NOTHING.

        The gate is the IDENTITY gate (D2): when the creator IS the recipient
        the fire's work runs in the creator's own turn, so a terminal
        ``[JOB_EVENT]`` fired back into it would be a self-echo with a
        double-wake risk. Nothing is armed — no row, no work id.
        """
        sfw = _sfw_module()
        manager = _FakeManager(watcher_repo=watcher_repo)

        arming = await sfw.arm_creator_watch(
            manager,
            schedule_config={"creator_instance_id": CREATOR},
            recipient_instance_id=CREATOR,
        )

        assert arming.armed is False, (
            "creator == recipient must NOT arm a watch (D2 identity gate)"
        )
        assert arming.job_id is None
        assert arming.reason, "a refusal MUST carry a machine-readable reason"
        assert _all_watch_rows(watcher_repo) == [], (
            "the self-alarm case must leave the watcher table EMPTY"
        )

    async def test_pin_b_two_fires_arm_two_rows_with_two_distinct_work_ids(
        self, watcher_repo, sfw_instances
    ):
        """(b) TWO fires of ONE schedule ⇒ TWO rows, TWO DISTINCT work ids.

        Delta-arm (D3): every fire mints its own uuid4, so the rows never
        collapse onto one handle and one fire never re-uses the other's row.
        """
        sfw = _sfw_module()
        manager = _FakeManager(watcher_repo=watcher_repo)
        config = {"creator_instance_id": CREATOR}

        first = await sfw.arm_creator_watch(
            manager, schedule_config=config, recipient_instance_id=RECIPIENT
        )
        second = await sfw.arm_creator_watch(
            manager, schedule_config=config, recipient_instance_id=RECIPIENT
        )

        assert first.armed is True and second.armed is True
        assert first.job_id != second.job_id, (
            "two fires MUST NOT share one work id (no row reuse)"
        )

        rows = _all_watch_rows(watcher_repo)
        assert len(rows) == 2, f"two fires must arm two rows, got {len(rows)}"
        assert {r.job_id for r in rows} == {first.job_id, second.job_id}
        assert {r.instance_id for r in rows} == {CREATOR}

    async def test_pin_c_no_creator_schedule_arms_nothing(
        self, watcher_repo, sfw_instances
    ):
        """(c) A creator-LESS (REST-shaped) schedule arms NOTHING.

        Written as a CONTRAST so the pin cannot be vacuously green: the same
        manager first arms a creator-bearing fire (ONE row), then the
        creator-less fire must leave the table UNCHANGED (still ONE row). If
        the arming were removed outright, the first half of the contrast is
        RED; if the creator-less fire armed anything, the second half is RED.
        """
        sfw = _sfw_module()
        manager = _FakeManager(watcher_repo=watcher_repo)

        armed = await sfw.arm_creator_watch(
            manager,
            schedule_config={"creator_instance_id": CREATOR},
            recipient_instance_id=RECIPIENT,
        )
        assert armed.armed is True, "the contrast arm must succeed"
        assert len(_all_watch_rows(watcher_repo)) == 1

        rest = await sfw.arm_creator_watch(
            manager,
            schedule_config={},  # the REST shape — NO creator_instance_id key
            recipient_instance_id=RECIPIENT,
        )

        assert rest.armed is False, (
            "a creator-less schedule must NOT arm a watch (D1)"
        )
        assert rest.job_id is None
        assert rest.reason, "a refusal MUST carry a machine-readable reason"
        assert len(_all_watch_rows(watcher_repo)) == 1, (
            "the creator-less fire must NOT add a row"
        )

    async def test_pin_cap_refusal_is_soft_and_arms_nothing(
        self, watcher_repo, sfw_instances
    ):
        """The cap is a SOFT refusal: the creator is not watched, the fire is not
        blocked (D3 — the firing path must never fail because of a watch)."""
        sfw = _sfw_module()
        manager = _FakeManager(watcher_repo=watcher_repo)

        for index in range(sfw.SYSTEM_WATCH_CAP):
            watcher_repo.add_watch(f"stuck-job-{index:04d}", CREATOR)

        arming = await sfw.arm_creator_watch(
            manager,
            schedule_config={"creator_instance_id": CREATOR},
            recipient_instance_id=RECIPIENT,
        )

        assert arming.armed is False, (
            "a creator at the watch cap must NOT be armed again"
        )
        assert arming.reason, "the cap refusal MUST carry a reason"
        assert len(_all_watch_rows(watcher_repo)) == sfw.SYSTEM_WATCH_CAP, (
            "the cap refusal must not write a row"
        )

    async def test_pin_repoint_moves_the_watch_to_the_authoritative_job_id(
        self, watcher_repo, sfw_instances
    ):
        """The dedup arm (matrix row H): the watch is RE-POINTED at the
        authoritative job id and the stale row is removed."""
        sfw = _sfw_module()
        manager = _FakeManager(watcher_repo=watcher_repo)

        stale = str(uuid.uuid4())
        authoritative = str(uuid.uuid4())
        watcher_repo.add_watch(stale, CREATOR)

        ok = await sfw.repoint_creator_watch(
            manager,
            creator_instance_id=CREATOR,
            stale_job_id=stale,
            authoritative_job_id=authoritative,
        )

        assert ok is True
        rows = _all_watch_rows(watcher_repo)
        assert [r.job_id for r in rows] == [authoritative], (
            "the stale row must be gone and the authoritative one present"
        )
        assert rows[0].instance_id == CREATOR

    def test_pin_cap_equals_the_tools_cap(self):
        """CAP EQUALITY: the service constant mirrors the tools' constant.

        ``daemon/tools/job_queue.py`` owns the canonical
        ``MAX_WATCHES_PER_INSTANCE``; the new service mirrors it as
        ``SYSTEM_WATCH_CAP``. The two must never drift.
        """
        from daemon.tools.job_queue import MAX_WATCHES_PER_INSTANCE

        sfw = _sfw_module()

        assert sfw.SYSTEM_WATCH_CAP == MAX_WATCHES_PER_INSTANCE, (
            "SYSTEM_WATCH_CAP must equal MAX_WATCHES_PER_INSTANCE "
            f"({MAX_WATCHES_PER_INSTANCE})"
        )
        assert isinstance(sfw.SYSTEM_WATCH_CAP, int)
        assert sfw.SYSTEM_WATCH_CAP > 0


# ── the fire call site ───────────────────────────────────────────────────────


class TestScheduleFireWatchCallSite:
    """The real fire path (``SchedulerAdapter._route_via_job_queue``)."""

    async def test_pin_a_call_site_arms_one_row_keyed_on_the_fires_work_id(
        self, watcher_repo, sfw_instances
    ):
        """(a, at the call site) A real fire arms ONE row keyed on the work id
        the fire actually used.

        The armed id must be the SAME handle the fire hands to the enqueue —
        otherwise the watch would sit on an id no work ever carries and the
        terminal event could never reach it.

        The arming is exercised THROUGH the real call site (no direct module
        import), so on a tree where the arming never happens the pin's RED
        comes from its own assertions, not from an import artefact.
        """
        manager = _FakeManager(watcher_repo=watcher_repo)

        await _fire(manager, creator=CREATOR)

        deliveries = manager.scheduler_calls()
        assert len(deliveries) == 1, (
            f"the fire must deliver exactly once, got {len(deliveries)}"
        )
        used_work_id = deliveries[0].get("work_id")
        assert used_work_id, (
            "the fire MUST hand the armed work id to the enqueue "
            "(the id-passthrough seam)"
        )

        rows = _all_watch_rows(watcher_repo)
        assert len(rows) == 1, f"EXACTLY ONE watch row expected, got {len(rows)}"
        assert rows[0].job_id == used_work_id, (
            "the watch must be keyed on the fire's own work id"
        )
        assert rows[0].instance_id == CREATOR

    async def test_pin_b_call_site_two_fires_arm_two_rows(
        self, watcher_repo, sfw_instances
    ):
        """(b, at the call site) TWO fires of ONE recurring schedule ⇒ TWO rows
        with TWO DISTINCT work ids.

        The arming is exercised THROUGH the real call site — the module is not
        imported here, so on a tree where the arming never happens the pin's
        RED comes from the row assertions ("got 0" / a reused work id), which
        is the behaviour's own failure, not an import artefact."""
        manager = _FakeManager(watcher_repo=watcher_repo)

        await _fire(manager, creator=CREATOR)
        await _fire(manager, creator=CREATOR)

        deliveries = manager.scheduler_calls()
        assert len(deliveries) == 2, (
            f"two fires must deliver twice, got {len(deliveries)}"
        )
        used = [d.get("work_id") for d in deliveries]
        assert all(used), "each fire must hand its own work id to the enqueue"
        assert used[0] != used[1], "two fires MUST NOT share one work id"

        rows = _all_watch_rows(watcher_repo)
        assert len(rows) == 2, f"two fires must arm two rows, got {len(rows)}"
        assert {r.job_id for r in rows} == set(used)
        assert {r.instance_id for r in rows} == {CREATOR}

    async def test_pin_c_call_site_without_creator_arms_nothing(
        self, watcher_repo, sfw_instances
    ):
        """(c, at the call site) A REST-shaped schedule (no creator key) arms
        NOTHING — and the contrast half keeps the pin non-vacuous."""
        with_creator = _FakeManager(watcher_repo=watcher_repo)
        await _fire(with_creator, creator=CREATOR)
        assert len(_all_watch_rows(watcher_repo)) == 1

        without_creator = _FakeManager(watcher_repo=watcher_repo)
        await _fire(without_creator, creator=None, source_id="sfw-pin-rest")

        rows = _all_watch_rows(watcher_repo)
        assert len(rows) == 1, (
            "the creator-less fire must NOT arm a row "
            f"(rows={[(r.job_id, r.instance_id) for r in rows]})"
        )
        assert {r.instance_id for r in rows} == {CREATOR}

    async def test_pin_e_the_fires_delivery_to_the_target_is_unchanged(
        self, watcher_repo, sfw_instances
    ):
        """(e) REGRESSION net — the fire's delivery to the TARGET is UNCHANGED.

        Same target instance, same message, same source, and EXACTLY ONE
        delivery: the watch is a SUBSCRIPTION, so it adds no wake and moves no
        wake (binding fence 1). This net must be GREEN on the pre-merge tree
        AND on the merged tree; its RED condition is "the fire's delivery was
        duplicated, retargeted or re-sourced".

        The creator's instance row IS seeded (``sfw_instances``) on purpose:
        ``job_watchers.instance_id`` keeps its FK to ``instances``, so without
        the row the arming would fail OPEN and the net could never observe a
        wake the watch might have added (the net would be vacuous with respect
        to the very behaviour it fences).
        """
        manager = _FakeManager(watcher_repo=watcher_repo)

        await _fire(manager, creator=CREATOR)

        deliveries = manager.scheduler_calls()
        assert len(deliveries) == 1, (
            "the watch must add NO wake — exactly one delivery expected, "
            f"got {len(deliveries)}"
        )
        delivery = deliveries[0]
        assert delivery["instance_id"] == RECIPIENT, (
            "the delivery target must be UNCHANGED (the mapped recipient)"
        )
        assert delivery["message"] == FIRE_MESSAGE, (
            "the delivered message must be UNCHANGED"
        )
        assert delivery["source"] == "scheduler", (
            "the delivery source must be UNCHANGED"
        )
        assert not [
            c
            for c in deliveries
            if c.get("instance_id") == CREATOR
        ], "the watch must not deliver anything to the creator at fire time"

    async def test_pin_e_reuse_instance_self_alarm_delivery_is_unchanged(
        self, watcher_repo, sfw_instances
    ):
        """(e, self-alarm leg) The ``reuse_instance`` fire still delivers to
        the pinned caller — and arms NOTHING (D2)."""
        manager = _FakeManager(watcher_repo=watcher_repo)

        await _fire(
            manager,
            creator=CREATOR,
            instance_mode="reuse_instance",
            mapping_instance_id=CREATOR,
        )

        deliveries = manager.scheduler_calls()
        assert len(deliveries) == 1
        assert deliveries[0]["instance_id"] == CREATOR
        assert _all_watch_rows(watcher_repo) == [], (
            "the self-alarm fire must arm NO watch row (D2)"
        )


# ── the real manager harness (the delivery + revival legs) ───────────────────


def _seed_system_default_project(engine: Engine) -> str:
    """Seed the system-default project row the manager paths validate.

    Idempotent — the manager's own bootstrap may have created it already.
    """
    from daemon import constants
    from daemon.repositories.project.models import Project, ProjectStatus

    now_iso = datetime.now(timezone.utc).isoformat()
    with Session(engine) as session:
        existing = session.get(Project, constants.SYSTEM_DEFAULT_PROJECT_ID)
        if existing is None:
            session.add(
                Project(
                    project_id=constants.SYSTEM_DEFAULT_PROJECT_ID,
                    name="_system_default",
                    project_type="system",
                    status=ProjectStatus.ACTIVE.value,
                    description="sched-fire-watch pin harness",
                    project_metadata={},
                    relationships={},
                    created_at=now_iso,
                    updated_at=now_iso,
                )
            )
            session.commit()
    return constants.SYSTEM_DEFAULT_PROJECT_ID


def _seed_system_queues(engine: Engine, project_id: str) -> None:
    """Provision the two system queues the job service resolves by name.

    ``JobQueueService.enqueue`` looks the default queue up BY NAME
    (``system_parallel_queue`` for message jobs, ``system_fifo_queue`` for
    task jobs) and REFUSES when the project's queues are missing — the pin
    needs the real enqueue path, so the queues are provisioned here.
    """
    from daemon.repositories.job_queue.queue_repository import JobQueueRepository

    repo = JobQueueRepository(engine)
    if repo.get_by_name(project_id, "system_parallel_queue") is None:
        repo.create(
            project_id=project_id,
            queue_name="system_parallel_queue",
            queue_type="parallel",
            concurrency_limit=5,
            is_system=True,
            description="sched-fire-watch pin harness",
        )
    if repo.get_by_name(project_id, "system_fifo_queue") is None:
        repo.create(
            project_id=project_id,
            queue_name="system_fifo_queue",
            queue_type="fifo",
            concurrency_limit=1,
            is_system=True,
            description="sched-fire-watch pin harness",
        )


@pytest.fixture
async def real_manager(sfw_engine, tmp_path):
    """A REAL ``InstanceManager`` over the file-backed SQLite engine.

    The manager is the production object the job-feedback observer and the
    work notifier hold: the terminal ``[JOB_EVENT]`` delivery runs through
    its REAL ``enqueue_message`` → ``InstanceMessagingService`` →
    ``_prepare_enqueued_message`` chain, which is where the terminal-instance
    REVIVAL lives (D5). The worker pool is disabled (the Task must stay
    PENDING for inspection — the LLM turn is out of scope).
    """
    import daemon.manager as daemon_manager_module
    from daemon.config import (
        AgentsConfig,
        Config,
        DaemonConfig,
        LLMConfig,
        LimitsConfig,
        PersistenceConfig,
    )
    from daemon.manager import InstanceManager
    from daemon.repositories.job_queue.lock_repository import LockRepository
    from daemon.repositories.job_queue.queue_repository import JobQueueRepository
    from daemon.repositories.job_queue.repository import JobRepository
    from daemon.services.job_lock_manager import JobLockManager
    from daemon.services.job_queue_service import JobQueueService

    project_id = _seed_system_default_project(sfw_engine)
    _seed_system_queues(sfw_engine, project_id)

    config = Config(
        llm=LLMConfig(
            base_url="https://api.openai.com/v1",
            api_key="test-key",
            model="gpt-4",
            temperature=0.7,
        ),
        limits=LimitsConfig(
            max_children_per_instance=3,
            instance_timeout_minutes=60,
        ),
        persistence=PersistenceConfig(
            db_path=str(tmp_path / "config-unused.db"),
            checkpoint_ttl_hours=168,
            checkpoint_cleanup_interval=24,
            max_instance_history=300,
        ),
        daemon=DaemonConfig(host="127.0.0.1", port=8079),
        agents=AgentsConfig(directory="./agents"),
    )

    with (
        patch(
            "daemon.migrations.runner.MigrationRunner.run_pending_migrations",
            return_value=[],
        ),
        patch(
            "daemon.manager.create_engine_from_config",
            return_value=sfw_engine,
        ),
    ):
        manager = InstanceManager(config)

    manager._loop = asyncio.get_running_loop()
    # No worker pool: the Task stays PENDING for DB inspection. Task
    # claim/consumption (the LLM turn) is out of scope for this pin.
    manager._worker_pool = None

    job_service = JobQueueService(
        repository=JobRepository(sfw_engine),
        lock_manager=JobLockManager(lock_repo=LockRepository(sfw_engine)),
        queue_repo=JobQueueRepository(sfw_engine),
        instance_manager=manager,
    )
    manager.set_job_queue_service(job_service)
    # The arming writes through this attribute (the tools' access seam).
    manager._watcher_repo = JobWatcherRepository(sfw_engine)

    return manager, project_id


class TestScheduleFireWatchDelivery:
    """(d) the BEHAVIOURAL pin — the terminal event REACHES and REVIVES."""

    async def test_pin_d_terminal_event_reaches_the_creator_and_revives_it(
        self, real_manager, sfw_engine
    ):
        """(d) The watched work reaching terminal actually DELIVERS the
        ``[JOB_EVENT]`` message to the creator AND revives a COMPLETED creator
        to RUNNING.

        This is deliberately NOT a row check. The failure signature of a dead
        notify chain is "an UNCLAIMED ``job_watchers`` row + zero delivered
        ``[JOB_EVENT]`` rows + zero ``work_notifier`` log lines" (incident
        ``cde5017f``) — a row assertion cannot see that class, so the pin
        asserts on the DELIVERED message (the durable ``message_queue`` row
        the real delivery wrote) and on the creator's STATUS.

        The chain exercised here is the REAL one: the real
        ``JobWatcherRepository`` CAS-claim → the real ``work_notifier`` →
        the real ``InstanceManager.enqueue_message`` → the real
        ``InstanceMessagingService._prepare_enqueued_message`` (the terminal
        revival).
        """
        from daemon.repositories.instance.repository import SQLModelInstanceRepository
        from daemon.repositories.job_queue.repository import JobRepository
        from daemon.repositories.task.repository import TaskRepository
        from daemon.services.work_resolver import WorkResolverService

        sfw = _sfw_module()
        manager, project_id = real_manager

        # The creator is COMPLETED at fire time (the Emperor's case: the
        # creator of a one-shot is usually gone by the time the work ends).
        _seed_instance(
            sfw_engine,
            instance_id=CREATOR,
            project_id=project_id,
            status=InstanceStatus.COMPLETED.value,
        )
        _seed_instance(
            sfw_engine,
            instance_id=TARGET,
            project_id=project_id,
            status=InstanceStatus.RUNNING.value,
        )

        arming = await sfw.arm_creator_watch(
            manager,
            schedule_config={"creator_instance_id": CREATOR},
            recipient_instance_id=TARGET,
        )
        assert arming.armed is True, (
            f"the creator must be armed; reason={arming.reason!r}"
        )
        work_id = arming.job_id

        # The watched work: the fire's own Task, now terminal.
        _seed_task(
            sfw_engine,
            work_id=work_id,
            instance_id=TARGET,
            status=TaskStatus.COMPLETED.value,
        )

        resolver = WorkResolverService(
            TaskRepository(sfw_engine),
            JobRepository(sfw_engine),
            SQLModelInstanceRepository(sfw_engine),
        )

        notified = await notify_work_watchers(
            work_id,
            "completed",
            instance_manager=manager,
            work_resolver=resolver,
            watcher_repo=manager._watcher_repo,
            result_summary="the scheduled task finished",
        )

        assert notified == 1, (
            "the terminal event must reach the creator (notify chain not live?)"
        )

        # (i) the creator ACTUALLY RECEIVED the [JOB_EVENT] message
        delivered = _message_rows(sfw_engine, CREATOR)
        assert delivered, (
            "the creator received NO message — the row existed but the event "
            "was never delivered (incident cde5017f signature)"
        )
        body = delivered[0].content
        assert "[JOB_EVENT]" in body, f"not a [JOB_EVENT] envelope: {body!r}"
        assert work_id[:8] in body, "the envelope must name the watched work"
        assert "completed" in body
        assert delivered[0].source == f"internal_agent:job_event:{work_id}:completed"

        # (ii) the COMPLETED creator was REVIVED to RUNNING (D5)
        assert _instance_status(sfw_engine, CREATOR) == InstanceStatus.RUNNING.value, (
            "a COMPLETED creator must be revived to RUNNING by the terminal "
            "delivery"
        )


class TestScheduleFireWatchIdPassthrough:
    """The id-passthrough seam (commission module 1)."""

    async def test_pin_work_id_lands_verbatim_on_task_and_jobitem(
        self, real_manager, sfw_engine
    ):
        """``enqueue_message_job(..., work_id=X)`` puts X VERBATIM on BOTH
        ``Task.work_id`` and ``JobItem.job_id``.

        This is the seam the watch rides on: the armed watch is keyed on the
        id the caller pre-generated, and the work that eventually terminalises
        must carry THAT id — otherwise the terminal event can never be
        correlated back to the watch.
        """
        manager, project_id = real_manager

        _seed_instance(
            sfw_engine,
            instance_id=TARGET,
            project_id=project_id,
            status=InstanceStatus.RUNNING.value,
        )

        work_id = str(uuid.uuid4())
        result = await manager.enqueue_message_job(
            instance_id=TARGET,
            message="the scheduled body",
            source="scheduler",
            work_id=work_id,
        )

        assert result.job_id == work_id, (
            "the returned job id must be the caller's work id verbatim"
        )
        with Session(sfw_engine) as session:
            task = session.exec(
                select(Task).where(Task.instance_id == TARGET)
            ).first()
        assert task is not None, "the Task row must exist"
        assert task.work_id == work_id, (
            "Task.work_id must carry the caller's work id verbatim"
        )
        with Session(sfw_engine) as session:
            job_item = session.get(JobItem, work_id)
        assert job_item is not None, "the JobItem row must exist"
        assert job_item.job_id == work_id, (
            "JobItem.job_id must carry the caller's work id verbatim"
        )

    async def test_pin_default_work_id_still_mints_a_fresh_uuid4(
        self, real_manager, sfw_engine
    ):
        """The DEFAULT (no ``work_id``) still mints a fresh uuid4 — the
        passthrough is additive and default-None (byte-identical for every
        existing caller)."""
        manager, project_id = real_manager

        _seed_instance(
            sfw_engine,
            instance_id=TARGET,
            project_id=project_id,
            status=InstanceStatus.RUNNING.value,
        )

        result = await manager.enqueue_message_job(
            instance_id=TARGET,
            message="the scheduled body",
            source="scheduler",
        )

        assert result.job_id, "the default path must still mint a job id"
        assert uuid.UUID(result.job_id).version == 4, (
            "the default path must mint a fresh uuid4"
        )
        with Session(sfw_engine) as session:
            task = session.exec(
                select(Task).where(Task.instance_id == TARGET)
            ).first()
        assert task is not None
        assert task.work_id == result.job_id, (
            "the default path keeps the Task/JobItem linkage contract"
        )
        with Session(sfw_engine) as session:
            job_item = session.get(JobItem, result.job_id)
        assert job_item is not None
        assert job_item.job_id == result.job_id
