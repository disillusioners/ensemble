"""Instance todo-graph model (todo-store-core module).

This module defines the :class:`InstanceTodoGraph` SQLModel used by the
durable per-instance todo store. ONE row per owning instance: the
frozen node-list snapshot (the plain dicts returned by
``TodoGraphManager.get_all()`` — exactly seven keys per node:
``id``, ``index``, ``text``, ``status``, ``comment``, ``next_ids``,
``subtasks`` where each subtask item is ``{id, text, status}``), an
optimistic-concurrency CAS counter, and the last-write timestamp.

Design posture:

* ``instance_id`` is the OWNING instance's own row id — no tree-root
  resolution, no FK to any other table (additive, rollback-inert; the
  POK-tables NO-FK posture). No extra indexes beyond the primary key.
* ``graph`` uses :class:`daemon.repositories.infra.types.JSONBType` so
  the single model definition stays portable across PostgreSQL
  (``JSONB``) and SQLite (``JSON``) — the house rule "PostgreSQL is
  the default, SQLite is for dev".
* ``version`` is the CAS counter the repository bumps on every
  committed mutation (0 = absent/never-written; first insert lands
  version 1). Cross-process lost-update prevention rides on it.
* ``updated_at`` is a naive-UTC ISO-8601 string
  (``datetime.now(timezone.utc).isoformat()``) written by the
  repository on every commit — string timestamps keep the row
  shape identical on both dialects, mirroring
  :class:`daemon.repositories.shared_meta_kv.models.SharedMetaKV`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Column, Integer, String
from sqlmodel import Field, SQLModel

from daemon.repositories.infra.types import JSONBType


class InstanceTodoGraph(SQLModel, table=True):
    """Durable per-instance todo graph row (one row per instance).

    The stored ``graph`` form IS the dict list returned by
    ``TodoGraphManager.get_all()`` — the frozen seven-key schema.
    Rehydration rebuilds :class:`TodoNode` objects from it verbatim.
    """

    __tablename__ = "instance_todo_graphs"

    instance_id: str = Field(
        sa_column=Column(String, primary_key=True, nullable=False),
        description="Owning instance's own row id (no tree-root resolution).",
    )
    graph: Any = Field(
        sa_column=Column(JSONBType, nullable=False),
        description="Frozen node list — the dicts returned by get_all().",
    )
    version: int = Field(
        sa_column=Column(Integer, nullable=False, default=0),
        description="Optimistic-concurrency CAS counter (first insert = 1).",
    )
    updated_at: str = Field(
        sa_column=Column(String, nullable=False),
        description="Naive-UTC ISO-8601 string written on every commit.",
    )
