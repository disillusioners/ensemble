"""Lane-local test kit for the chat-bound instance lifecycle pins (PHASE 8).

Why this module exists
----------------------
The plan forbids editing ``tests/conftest.py`` (§11.2 PHASE 8: "NO
``tests/conftest.py`` edit — shared fixtures go in a lane-local helper
module"), so the shared SQLite engine / row seeders / manager double used
by the twelve ``tests/unit/test_supersession_*.py`` pin files live here.

Import discipline (A/B-critical)
--------------------------------
This module MUST import cleanly on the BASE tree, because two of the
twelve files carry NEGATIVE CONTROLS that have to stay GREEN at base
(P-2's baseline column and P-9's N-1/N-2/N-3). Therefore:

* nothing here imports ``daemon.services.supersession`` /
  ``daemon.repositories.supersession`` at module scope;
* the supersession model import is GUARDED (the table is simply absent at
  base) and exposed as :data:`SUPERSESSION_MODELS_AVAILABLE`;
* every head-only helper (:func:`write_supersession_row`, …) imports its
  supersession symbol INSIDE the function, so a base-tree call raises a
  plain ``ImportError`` (the RED the A/B convention wants) instead of
  breaking collection for the control tests.

SQLite only: no DB, no network, no daemon boot (plan §10.1 "SQLite lane").
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, select

# ── model imports (every one of these exists on the BASE tree) ────────────
import daemon.repositories.dependency_bus.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.instance_ops.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.job_queue.stored_watch_models  # noqa: F401
import daemon.repositories.job_queue.watcher_models  # noqa: F401
import daemon.repositories.message_queue.models  # noqa: F401
import daemon.repositories.mission_record.models  # noqa: F401
import daemon.repositories.report_injection.models  # noqa: F401
import daemon.repositories.room.models  # noqa: F401
import daemon.repositories.source.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401

from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.write_pause_guard import WritePauseGuard

try:  # head-only: the dedicated record table (plan §8.5)
    import daemon.repositories.supersession.models  # noqa: F401

    SUPERSESSION_MODELS_AVAILABLE = True
except Exception:  # noqa: BLE001 — base tree: the table does not exist
    SUPERSESSION_MODELS_AVAILABLE = False


# ── engine ────────────────────────────────────────────────────────────────


def make_engine() -> Engine:
    """A fresh in-memory SQLite engine with every imported table created.

    ``StaticPool`` keeps ONE connection alive so the in-memory database
    survives across the sync/async thread hops the services use
    (``asyncio.to_thread`` in the gates and the releasers).
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return engine


# ── instance rows ─────────────────────────────────────────────────────────


def seed_instance(
    engine: Engine,
    *,
    instance_id: str | None = None,
    status: str = "idle",
    version: int = 1,
    metadata: dict[str, Any] | None = None,
    agent_id: str = "leader",
    parent_id: str | None = None,
) -> str:
    """Insert one ``instances`` row and return its id."""
    iid = instance_id or f"inst-{uuid.uuid4().hex[:10]}"
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=iid,
                agent_id=agent_id,
                agent_name=agent_id,
                agent_dir=f"/tmp/{agent_id}",
                parent_id=parent_id,
                status=status,
                version=version,
                instance_metadata=dict(metadata or {}),
            )
        )
        session.commit()
    return iid


def instance_row(engine: Engine, instance_id: str) -> Instance | None:
    with Session(engine) as session:
        return session.get(Instance, instance_id)


def instance_status(engine: Engine, instance_id: str) -> str | None:
    row = instance_row(engine, instance_id)
    return None if row is None else str(row.status)


def instance_metadata(engine: Engine, instance_id: str) -> dict[str, Any]:
    row = instance_row(engine, instance_id)
    return dict(row.instance_metadata or {}) if row is not None else {}


def set_instance_status(engine: Engine, instance_id: str, status: str) -> None:
    with Session(engine) as session:
        row = session.get(Instance, instance_id)
        if row is None:
            raise AssertionError(f"no instance row for {instance_id}")
        row.status = status
        session.add(row)
        session.commit()


# ── the dedicated supersession record (head-only helpers) ─────────────────


def write_supersession_row(
    engine: Engine,
    *,
    predecessor_instance_id: str,
    successor_instance_id: str,
    status: str = "pending",
    binding_source_id: str = "src-1",
    binding_external_user_id: str = "user-1",
    forwarded_chat_rows: int = 0,
    released_handles: Any | None = None,
    settled_at: str | None = None,
) -> str:
    """Insert one ``instance_supersessions`` row directly; return its id."""
    from daemon.repositories.supersession.models import InstanceSupersession

    with Session(engine) as session:
        row = InstanceSupersession(
            predecessor_instance_id=predecessor_instance_id,
            successor_instance_id=successor_instance_id,
            binding_source_id=binding_source_id,
            binding_external_user_id=binding_external_user_id,
            forwarded_chat_rows=forwarded_chat_rows,
            status=status,
        )
        if released_handles is not None:
            row.released_handles = released_handles
        if settled_at is not None:
            row.settled_at = settled_at
        session.add(row)
        session.commit()
        return row.id


def supersession_rows(engine: Engine, predecessor_instance_id: str) -> list[Any]:
    from daemon.repositories.supersession.models import InstanceSupersession

    with Session(engine) as session:
        return list(
            session.exec(
                select(InstanceSupersession).where(
                    InstanceSupersession.predecessor_instance_id
                    == predecessor_instance_id
                )
            ).all()
        )


def supersession_row(engine: Engine, predecessor_instance_id: str) -> Any | None:
    rows = supersession_rows(engine, predecessor_instance_id)
    return rows[0] if rows else None


# ── generic row helpers ───────────────────────────────────────────────────


def count_rows(engine: Engine, table: str, where: str = "", params: dict | None = None) -> int:
    sql = f"SELECT COUNT(*) FROM {table}"
    if where:
        sql += f" WHERE {where}"
    with Session(engine) as session:
        return int(session.execute(text(sql), params or {}).scalar() or 0)


def all_rows(engine: Engine, table: str, where: str = "", params: dict | None = None) -> list[Any]:
    sql = f"SELECT * FROM {table}"
    if where:
        sql += f" WHERE {where}"
    with Session(engine) as session:
        return list(session.execute(text(sql), params or {}).mappings().all())


# ── doubles ───────────────────────────────────────────────────────────────


class SettingsStub:
    """The minimal ``SettingsService`` surface the two managed reads use."""

    def __init__(
        self,
        overrides: dict[str, Any] | None = None,
        *,
        raise_on_read: bool = False,
    ) -> None:
        self._overrides = dict(overrides or {})
        self._raise = raise_on_read
        self.reads = 0

    def get_overrides(self) -> dict[str, Any]:
        self.reads += 1
        if self._raise:
            raise RuntimeError("settings read failed (test double)")
        return dict(self._overrides)


def make_manager(engine: Engine, **extra: Any) -> SimpleNamespace:
    """A manager double carrying the attributes the fence sites read.

    ``engine`` / ``_engine`` (both spellings are read in the tree),
    ``_instance_repository`` (the real repository over the same engine),
    ``_settings_service`` (absent ⇒ the ABSENT-key resolution),
    ``write_guard`` (a real ``WritePauseGuard``), and the enqueue
    prelude's ``_deferred_question_pause`` seam.
    """
    manager = SimpleNamespace(
        engine=engine,
        _engine=engine,
        _instance_repository=SQLModelInstanceRepository(engine=engine),
        _settings_service=None,
        write_guard=WritePauseGuard(),
        # a container (the prelude does ``instance_id in ...``) — the real
        # manager holds a set of ids mid-deferred-pause.
        _deferred_question_pause=set(),
        _graph_tasks={},
        _request_registry=None,
    )
    for key, value in extra.items():
        setattr(manager, key, value)
    return manager


def make_messaging_service(manager: Any) -> Any:
    """An ``InstanceMessagingService`` with only the prelude's seams wired.

    ``_prepare_enqueued_message`` reads exactly four ``self`` attributes
    (``_manager``, ``_cancellation_service``); everything else it touches
    is module-level. Building the real class via ``__new__`` keeps the
    prelude itself REAL (no mock on the write path).
    """
    from daemon.services.instance_messaging import InstanceMessagingService

    service = InstanceMessagingService.__new__(InstanceMessagingService)
    service._manager = manager
    service._cancellation_service = SimpleNamespace(is_shutting_down=False)
    return service


def chat_source(user: str = "user-1") -> str:
    """A POSITIVE chat source string (the ``is_chat_source`` prefix rule)."""
    return f"discord:{user}"


__all__ = [
    "Instance",
    "InstanceStatus",
    "SQLModelInstanceRepository",
    "SUPERSESSION_MODELS_AVAILABLE",
    "SettingsStub",
    "WritePauseGuard",
    "all_rows",
    "chat_source",
    "count_rows",
    "instance_metadata",
    "instance_row",
    "instance_status",
    "make_engine",
    "make_manager",
    "make_messaging_service",
    "seed_instance",
    "set_instance_status",
    "supersession_row",
    "supersession_rows",
    "write_supersession_row",
]
