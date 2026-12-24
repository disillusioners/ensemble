"""Shared fixtures for the futurer overnight sweep's unit tests.

HERMETIC BY CONSTRUCTION
------------------------

Every fixture here is IN-MEMORY: an SQLite engine created per test, the
sweep's OWN tables created on it, and no live daemon, no live DB, no
network and no HOME-derived path anywhere.  The house rule is explicit —
"test scripts must NEVER resolve live-shaped paths" — and every path in
this package comes from pytest's ``tmp_path``.
"""
from __future__ import annotations

import os
from typing import Any

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool

# Importing the models registers their tables on ``SQLModel.metadata``.
from daemon.models.board import BoardItem, BoardItemTag, BoardNote  # noqa: F401
from daemon.repositories.anomaly.models import AnomalyCluster, AnomalyReport  # noqa: F401
from daemon.repositories.bash_spawn.models import (  # noqa: F401
    BashSpawnPathHint,
    BashSpawnRecord,
)
from daemon.repositories.engine.models import EngineJob  # noqa: F401
from daemon.repositories.instance.models import (  # noqa: F401
    Instance,
    InstanceHierarchy,
)
from daemon.repositories.job_queue.models import (  # noqa: F401
    DeadLetterItem,
    JobItem,
    JobLock,
)
from daemon.repositories.message_metadata.models import MessageMetadata  # noqa: F401
from daemon.repositories.message_queue.models import MessageQueue  # noqa: F401
from daemon.repositories.pok.models import (  # noqa: F401
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.repositories.report_injection.models import ReportInjection  # noqa: F401
from daemon.repositories.project.models import Project  # noqa: F401
from daemon.repositories.room.models import (  # noqa: F401
    ChatRoom,
    ChatRoomMember,
    RoomMessage,
)
from daemon.repositories.source.models import SourceConfig  # noqa: F401
from daemon.repositories.task.models import Task  # noqa: F401
from daemon.repositories.todo_graph.models import InstanceTodoGraph  # noqa: F401
from sqlmodel import SQLModel

#: EVERY table the extended consult audit (plan §6.6) names — plus the
#: two the dormancy leg counts (``engine_jobs`` / ``source_configs``).
AUDIT_TABLES: tuple[str, ...] = (
    "anomaly_reports",
    "project_operating_knowledge",
    "pok_write_gate_ledger",
    "job_queue_items",
    "board_items",
    "board_notes",
    "instance_todo_graphs",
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
    "anomaly_clusters",
    "board_item_tags",
    "job_locks",
    "dead_letter_items",
    "chatroom_members",
    "project_operating_knowledge_embeddings",
    "engine_jobs",
    "source_configs",
)

#: Fixture-support tables — NOT audit targets, but the FK parents the
#: audit tables need (``job_queue_items.queue_id`` → ``job_queues``,
#: ``board_items.project_id`` → ``projects``).
SUPPORT_TABLES: tuple[str, ...] = ("job_queues", "projects")

#: The project id the fixtures write under.  It is NOT the system-default
#: project — the POK store refuses writes to that one.
TEST_PROJECT_ID = "83da04de-a410-4fb5-9e92-251a99d28a52"


def _tables_by_name(names: tuple[str, ...]) -> list[Any]:
    """The SQLModel table objects for ``names`` — a miss is a hard error."""
    by_name = dict(SQLModel.metadata.tables)
    missing = [name for name in names if name not in by_name]
    if missing:
        raise RuntimeError("missing model tables: %s" % ", ".join(missing))
    return [by_name[name] for name in names]


@pytest.fixture
def sweep_engine() -> Any:
    """An in-memory SQLite engine carrying the sweep's tables."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection: Any, _record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    SQLModel.metadata.create_all(
        engine, tables=_tables_by_name(AUDIT_TABLES + SUPPORT_TABLES)
    )
    yield engine
    engine.dispose()


@pytest.fixture
def sweep_project(sweep_engine: Any) -> str:
    """A project row — the board's ``project_id`` FK points at it."""
    from sqlmodel import Session

    from daemon.repositories.project.models import Project

    with Session(sweep_engine) as session:
        session.add(Project(project_id=TEST_PROJECT_ID, name="futurer-sweep-test"))
        session.commit()
    return TEST_PROJECT_ID


@pytest.fixture
def board_service(sweep_engine: Any) -> Any:
    """A real :class:`BoardService` on the in-memory engine."""
    from daemon.services.board_service import BoardService

    return BoardService(sweep_engine)


@pytest.fixture
def pok_service(sweep_engine: Any) -> Any:
    """A real :class:`POKService` on the in-memory engine."""
    from daemon.services.pok_service import POKService

    return POKService(sweep_engine)


@pytest.fixture
def armed_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The arm switch ON, in a SCRATCH environment (never the live one)."""
    monkeypatch.setenv("ENSEMBLE_FUTURER_SWEEP_ENABLED", "true")
