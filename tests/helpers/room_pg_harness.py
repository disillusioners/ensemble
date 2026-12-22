"""Real-PostgreSQL harness for the room substrate's PG leg.

WHAT THIS OWNS
--------------
A disposable SCRATCH SCHEMA inside the house's PostgreSQL TEST database
(``ensemble_test``) plus the engine scoped to it:

* :func:`pg_room_scratch` resolves the ``PG_TEST_*`` coordinates (the
  daemon's own ``POSTGRES_*`` is the fallback, the repo's PG-lane
  convention), CREATEs a uniquely-named ``room_pg_<hex>`` schema, runs
  ``SQLModel.metadata.create_all`` for the room-substrate tables INSIDE
  it, yields the :class:`RoomPGScratch` handle, and DROPs the schema
  (CASCADE) in a ``finally``.
* :class:`RoomPGScratch` is that handle: the live engine, the schema
  name, the base URL, :meth:`RoomPGScratch.fresh_engine` (a SECOND
  engine on the same schema — the restart-survival proof) and
  :meth:`RoomPGScratch.schema_exists`.

WHY A SCRATCH SCHEMA (not a disposable database)
------------------------------------------------
The authenticating role is not a superuser and has ``createdb=False``,
so ``CREATE DATABASE`` cannot run. It CAN create schemas in
``ensemble_test`` (the database the house's PG test lanes already use).

WHY ``search_path`` IS THE SCRATCH SCHEMA ONLY (no ``,public``)
---------------------------------------------------------------
Unqualified table names must resolve to the scratch tables and to
nothing else. With ``public`` on the path, a ``chatrooms`` table that a
concurrent ``pytest -m postgres`` run (or an earlier one) left in
``ensemble_test.public`` would SHADOW the scratch one: ``create_all``'s
``has_table`` check is search-path-aware and would SKIP the scratch
DDL, after which every statement would read/write the PUBLIC table.
The scratch schema alone keeps the leg hermetic and leaves ``public``
untouched.

FAIL-LOUD (the commissioner's ruling)
-------------------------------------
Nothing here skips. A missing coordinate, a non-loopback host, a
live-shaped database name or an unreachable server is a ``pytest.fail``
with a diagnostic message: a skip would turn the gate into a
disclosure.

TEARDOWN LOCK HAZARD
--------------------
An open repository ``Session`` holds a transaction, and ``DROP SCHEMA
... CASCADE`` then BLOCKS behind it. So the harness disposes the engine
(``NullPool``: every connection closes) BEFORE the drop, sets a
``statement_timeout`` on the drop connection, drops in a ``finally``,
and VERIFIES afterwards that the schema is gone.
"""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel

from daemon.repositories.instance.models import Instance
from daemon.repositories.room.models import (
    ChatRoom,
    ChatRoomMember,
    RoomMessage,
)
from daemon.repositories.supersession.models import InstanceSupersession

__all__ = [
    "PG_SCRATCH_PREFIX",
    "ROOM_PG_TABLES",
    "RoomPGScratch",
    "pg_room_scratch",
    "pg_schema_exists",
]

#: The scratch-schema name prefix. Every schema this harness creates is
#: ``room_pg_<12 hex>`` and is dropped before the handle goes away.
PG_SCRATCH_PREFIX = "room_pg"

#: The room-substrate tables (plus their two read-side dependencies)
#: created inside the scratch schema. Order does not matter to
#: ``create_all`` (it sorts by dependency), but the FK parents
#: (``chatrooms``, ``instances``) are listed for the reader.
ROOM_PG_TABLES = [
    ChatRoom.__table__,
    ChatRoomMember.__table__,
    RoomMessage.__table__,
    Instance.__table__,
    InstanceSupersession.__table__,
]

#: Hosts the leg may contact. The disposable PG is LOCAL; anything else
#: (notably the live nest at 10.44.0.2) is refused, never contacted.
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "::1"})

#: Databases the leg refuses outright, whatever the environment says.
_FORBIDDEN_DATABASES = frozenset({"ensemble_prod", "ensemble_prod_test"})

#: Per-statement cap on the scoped engine and on the teardown connection:
#: a blocked DROP raises inside its own bound instead of hanging.
PG_STATEMENT_TIMEOUT_MS = 60_000


def _resolve_url() -> URL:
    """The PG coordinates, or a LOUD failure (never a skip)."""
    host = os.environ.get("PG_TEST_HOST") or os.environ.get("POSTGRES_HOST")
    port = os.environ.get("PG_TEST_PORT") or os.environ.get("POSTGRES_PORT")
    database = os.environ.get("PG_TEST_DB") or os.environ.get("POSTGRES_DB")
    user = os.environ.get("PG_TEST_USER") or os.environ.get("POSTGRES_USER")
    password = os.environ.get("PG_TEST_PASSWORD") or os.environ.get(
        "POSTGRES_PASSWORD"
    )
    if not (host and database and user and password):
        pytest.fail(
            "PostgreSQL coordinates are not configured for the room PG leg "
            "(set PG_TEST_HOST/PORT/DB/USER/PASSWORD, or the daemon's "
            "POSTGRES_*). This leg is a GATE: it fails loudly instead of "
            "skipping."
        )
    if database in _FORBIDDEN_DATABASES:
        pytest.fail(
            f"refusing to run the room PG leg against {database!r} — a "
            "LIVE database. Use the test database (ensemble_test)."
        )
    if host not in _LOOPBACK_HOSTS:
        pytest.fail(
            f"refusing to contact a non-loopback PostgreSQL host {host!r} "
            f"(allowed: {sorted(_LOOPBACK_HOSTS)}) — the room PG leg runs "
            "against the LOCAL disposable server only."
        )
    return URL.create(
        drivername="postgresql+psycopg",
        username=user,
        password=password,
        host=host,
        port=int(port or 5432),
        database=database,
    )


def _connect_args(schema: str) -> dict[str, str]:
    """The libpq session options scoping an engine to ``schema``.

    ``search_path`` is the scratch schema ONLY (see the module docstring)
    and ``statement_timeout`` bounds every statement (including a
    teardown-blocking one).
    """
    return {
        "options": (
            f"-c search_path={schema} "
            f"-c statement_timeout={PG_STATEMENT_TIMEOUT_MS}"
        )
    }


def pg_schema_exists(url: URL, schema: str) -> bool:
    """Does ``schema`` exist in the database ``url`` points at?"""
    admin = create_engine(url, poolclass=NullPool, future=True)
    try:
        with admin.connect() as conn:
            return (
                conn.execute(
                    text("SELECT to_regnamespace(:s) IS NOT NULL"),
                    {"s": schema},
                ).scalar()
                is True
            )
    finally:
        admin.dispose()


@dataclass
class RoomPGScratch:
    """One disposable scratch schema + the engine scoped to it."""

    url: URL
    schema: str
    engine: Engine

    def fresh_engine(self) -> Engine:
        """A SECOND engine on the SAME schema (the restart-survival proof).

        The caller owns disposal. A new engine means a new pool and new
        connections: nothing in-process survives from the first one.
        """
        return create_engine(
            self.url,
            poolclass=NullPool,
            future=True,
            connect_args=_connect_args(self.schema),
        )

    def schema_exists(self) -> bool:
        return pg_schema_exists(self.url, self.schema)


@contextmanager
def pg_room_scratch(prefix: str = PG_SCRATCH_PREFIX) -> Iterator[RoomPGScratch]:
    """A scratch-schema-scoped PG engine over the room-substrate tables.

    Raises (``pytest.fail``) rather than skipping when PostgreSQL is
    unconfigured, refused or unreachable. Drops the schema in a
    ``finally`` and verifies it is gone.
    """
    url = _resolve_url()
    schema = f"{prefix}_{uuid.uuid4().hex[:12]}"
    admin = create_engine(url, poolclass=NullPool, future=True)
    created = False
    try:
        try:
            with admin.begin() as conn:
                conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            created = True
        except Exception as exc:  # noqa: BLE001 — fail loud, never skip
            pytest.fail(
                f"PostgreSQL unreachable at {url}: {type(exc).__name__}: "
                f"{exc} — the room PG leg is a GATE (no skip): start the "
                "local server and export PG_TEST_* (or POSTGRES_*)"
            )
        engine = create_engine(
            url,
            poolclass=NullPool,
            future=True,
            connect_args=_connect_args(schema),
        )
        try:
            SQLModel.metadata.create_all(engine, tables=ROOM_PG_TABLES)
            yield RoomPGScratch(url=url, schema=schema, engine=engine)
        finally:
            # Dispose FIRST: NullPool closes every connection, so no
            # repository Session can still hold a transaction that
            # DROP SCHEMA ... CASCADE would block behind.
            engine.dispose()
    finally:
        if created:
            try:
                with admin.connect() as conn:
                    conn.execute(
                        text(
                            f"SET statement_timeout = "
                            f"{PG_STATEMENT_TIMEOUT_MS}"
                        )
                    )
                    conn.execute(
                        text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
                    )
                    conn.commit()
                    left = conn.execute(
                        text("SELECT to_regnamespace(:s)"), {"s": schema}
                    ).scalar()
                if left is not None:
                    raise RuntimeError(
                        f"scratch schema {schema!r} survived the drop"
                    )
            finally:
                admin.dispose()
        else:
            admin.dispose()
