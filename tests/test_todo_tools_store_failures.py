"""Durable-store behavior of the todo TOOLS (``daemon.tools.todo_tools``).

The 11 tools are a thin facade over ``manager._todo_manager``. In
production that is
:class:`daemon.services.todo_store.PersistentTodoManager` (DB source of
truth + RAM cache), so the tools must:

  1. **Fail loud** on a durable-tier failure — a typed
     ``ERROR: todo store unavailable`` / ``ERROR: todo store conflict``
     string, never a fake empty success.
  2. **Never block the event loop** — every store call runs on the
     ``db-offload`` seam's worker thread.
  3. **Rehydrate** on a cache miss (a "restart" reads the committed graph
     back through the tools).
  4. **Keep the frozen shapes** byte-identical on success (the 7-key node
     schema and the documented return-string prefixes) while persisting
     every mutation BEFORE the tool acks it.

Harness: a real ``PersistentTodoManager`` over an in-memory SQLite
engine (``StaticPool`` so the offload thread and the loop thread share
one connection), plus a recording / fault-injecting repository subclass.
"""

from __future__ import annotations

import asyncio
import threading
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

import daemon.repositories.todo_graph.models  # noqa: F401 — register the table
from daemon.repositories.todo_graph.repository import TodoGraphRepository
from daemon.services.todo_manager import TodoGraphManager
from daemon.services.todo_store import (
    PersistentTodoManager,
    TodoStoreConflictError,
)

INSTANCE_ID = "test-instance-id"


@pytest.fixture(autouse=True)
async def _bind_the_offload_seam_to_this_loop():
    """Bind the off-loop seam to THIS test's event loop.

    The ``db_offload`` seam captures its loop ONCE (correct in production:
    one process, one loop) but pytest-asyncio gives every async test its
    OWN loop, so a stale gate would wedge with "Future attached to a
    different loop". ``configure(loop=...)`` is the seam's own public
    re-configuration entry point.
    """
    from daemon.services import db_offload

    db_offload.configure(loop=asyncio.get_running_loop())
    yield


@pytest.fixture()
def engine():
    """One shared in-memory SQLite engine (StaticPool: one connection)."""
    eng = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(eng)
    return eng


class _RecordingRepo(TodoGraphRepository):
    """Repository that records the thread of every DB call (off-loop pin).

    Optionally raises ``sqlalchemy.exc.OperationalError`` for the named
    operations (``load`` / ``save`` / ``delete``) to simulate the durable
    tier being unavailable.
    """

    def __init__(self, engine, *, fail_on=()):
        super().__init__(engine)
        self.fail_on = set(fail_on)
        self.threads: list[str] = []

    def _enter(self, op: str) -> None:
        self.threads.append(threading.current_thread().name)
        if op in self.fail_on:
            raise OperationalError(op, None, Exception(f"{op} exploded"))

    def load(self, instance_id):  # noqa: D102 — narrow override
        self._enter("load")
        return super().load(instance_id)

    def save(self, instance_id, nodes, expected_version):  # noqa: D102
        self._enter("save")
        return super().save(instance_id, nodes, expected_version)

    def delete(self, instance_id, expected_version):  # noqa: D102
        self._enter("delete")
        return super().delete(instance_id, expected_version)


class _RecordingStore:
    """Duck-typed wrapper over the durable manager that records each call's thread.

    The recorded thread is the thread the TOOL dispatched the store call
    to — exactly the property the off-loop pin asserts.
    """

    def __init__(self, inner: PersistentTodoManager):
        self._inner = inner
        self.threads: list[str] = []

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if not callable(attr):
            return attr

        def _recording(*args, **kwargs):
            self.threads.append(threading.current_thread().name)
            return attr(*args, **kwargs)

        return _recording


def _make_manager(todo_manager) -> MagicMock:
    """Mock ``InstanceManager`` carrying ``todo_manager`` at the store slot."""
    manager = MagicMock()
    manager._todo_manager = todo_manager
    return manager


def _build_tools(manager: MagicMock) -> dict:
    """Build the 11 tools, keyed by name."""
    from daemon.tools.todo_tools import create_todo_tools

    return {
        t.name: t
        for t in create_todo_tools(
            manager=manager,
            current_instance_id=INSTANCE_ID,
            live_event_hub=None,
        )
    }


def _persistent(engine, repo=None) -> PersistentTodoManager:
    """A fresh durable manager over ``engine`` (the 'restart' unit)."""
    return PersistentTodoManager(
        TodoGraphManager(),
        repo if repo is not None else TodoGraphRepository(engine),
    )


# =============================================================================
# 1. Fail loud
# =============================================================================


class TestFailLoud:
    """A durable-tier failure is a typed ERROR string, never a silent success."""

    async def test_create_with_failing_save_returns_unavailable_and_persists_nothing(
        self, engine
    ):
        """``todo_list_create`` on a failing save → typed ERROR, no row written."""
        repo = _RecordingRepo(engine, fail_on={"save"})
        manager = _make_manager(_persistent(engine, repo))
        tools = _build_tools(manager)

        result = await tools["todo_list_create"].coroutine(items=["A", "B"])

        assert result.startswith("ERROR: todo store unavailable")
        assert "nothing was persisted" in result
        # Nothing committed: a fresh manager over the SAME engine sees empty.
        assert _persistent(engine).get_all(INSTANCE_ID) == []

    async def test_view_on_cache_miss_with_failing_load_returns_unavailable(
        self, engine
    ):
        """``todo_view`` with a failing load → typed ERROR (never fake empty)."""
        repo = _RecordingRepo(engine, fail_on={"load"})
        manager = _make_manager(_persistent(engine, repo))
        tools = _build_tools(manager)

        result = await tools["todo_view"].coroutine()

        assert result.startswith("ERROR: todo store unavailable")
        assert "No todo items." not in result

    async def test_clear_with_failing_delete_returns_unavailable(self, engine):
        """``todo_clear`` on a failing delete → typed ERROR."""
        repo = _RecordingRepo(engine, fail_on={"delete"})
        manager = _make_manager(_persistent(engine, repo))
        tools = _build_tools(manager)

        result = await tools["todo_clear"].coroutine()

        assert result.startswith("ERROR: todo store unavailable")

    async def test_conflict_returns_the_typed_conflict_string(
        self, engine, monkeypatch
    ):
        """A ``TodoStoreConflictError`` from the store → typed conflict ERROR."""
        store = _persistent(engine)
        manager = _make_manager(store)
        tools = _build_tools(manager)

        def _conflict(*args, **kwargs):
            raise TodoStoreConflictError("CAS lost twice")

        monkeypatch.setattr(store, "create", _conflict)

        result = await tools["todo_list_create"].coroutine(items=["A"])

        assert result.startswith("ERROR: todo store conflict")
        assert "todo_view" in result


# =============================================================================
# 2. Off-loop pin
# =============================================================================


class TestOffLoop:
    """Every store call of every tool runs on the ``db-offload`` worker."""

    async def test_every_tool_dispatches_off_the_loop(self, engine):
        """Drive all 11 tools; every recorded call ran on ``db-offload``."""
        store = _RecordingStore(_persistent(engine))
        tools = _build_tools(_make_manager(store))

        await tools["todo_graph_create"].coroutine(
            nodes=[
                {"id": "n-a", "text": "A"},
                {"id": "n-b", "text": "B"},
            ],
            edges=[{"from": "n-a", "to": "n-b"}],
        )
        await tools["todo_graph_create"].coroutine(
            nodes=[
                {"id": "n-a", "text": "A"},
                {"id": "n-b", "text": "B"},
                {"id": "n-c", "text": "C"},
            ]
        )
        await tools["todo_graph_add_edge"].coroutine(from_id="n-a", to_id="n-c")
        await tools["todo_graph_remove_edge"].coroutine(from_id="n-a", to_id="n-c")
        await tools["todo_graph_add_subtask"].coroutine(node_id="n-a", list=["child"])
        subtask_id = store._inner.get_all(INSTANCE_ID)[0]["subtasks"][0]["id"]
        await tools["todo_graph_update_subtask"].coroutine(
            node_id="n-a", subtask_id=subtask_id, status="done"
        )
        await tools["todo_graph_update"].coroutine(node_id="n-a", status="in_progress")
        await tools["todo_list_update"].coroutine(index=0, status="pending")
        await tools["todo_view"].coroutine()
        await tools["todo_graph_remove_subtask"].coroutine(
            node_id="n-a", subtask_id=subtask_id
        )
        await tools["todo_list_create"].coroutine(items=["flat"])
        await tools["todo_graph_create"].coroutine(nodes=[{"id": "n-c", "text": "C"}])
        await tools["todo_clear"].coroutine()

        assert store.threads, "the tools never reached the store"
        assert all(
            name.startswith("db-offload") for name in store.threads
        ), f"a store call ran on the loop thread: {store.threads}"

    async def test_repository_calls_are_off_loop_and_direct_calls_are_not(
        self, engine
    ):
        """Teeth: the repo thread pin is real — a direct call stays on the loop."""
        repo = _RecordingRepo(engine)
        manager = _make_manager(_persistent(engine, repo))
        tools = _build_tools(manager)

        await tools["todo_list_create"].coroutine(items=["A"])

        assert repo.threads, "the tool never touched the repository"
        assert all(name.startswith("db-offload") for name in repo.threads)

        # Teeth: called directly on the loop thread, the SAME probe records
        # the loop thread's name instead.
        repo.threads.clear()
        loop_thread = threading.current_thread().name
        repo.load(INSTANCE_ID)
        assert repo.threads == [loop_thread]
        assert not loop_thread.startswith("db-offload")


# =============================================================================
# 3. Rehydration through the tools
# =============================================================================


class TestRehydration:
    """A fresh store over the same engine reads the graph back via the tools."""

    async def test_view_reads_the_committed_graph_after_restart(self, engine):
        """``todo_list_create`` → a FRESH manager + tools → ``todo_view`` shows it."""
        await _build_tools(_make_manager(_persistent(engine)))[
            "todo_list_create"
        ].coroutine(items=["Setup", "Build", "Test"])

        fresh_tools = _build_tools(_make_manager(_persistent(engine)))
        result = await fresh_tools["todo_view"].coroutine()

        assert "Current todo graph:" in result
        assert "Setup" in result and "Build" in result and "Test" in result

    async def test_clear_is_durable_across_restart(self, engine):
        """``todo_clear`` through the tool → a fresh manager sees empty."""
        tools = _build_tools(_make_manager(_persistent(engine)))
        await tools["todo_list_create"].coroutine(items=["A"])
        await tools["todo_clear"].coroutine()

        assert _persistent(engine).get_all(INSTANCE_ID) == []


# =============================================================================
# 4. Frozen shapes
# =============================================================================

SEVEN_KEYS = {
    "id",
    "index",
    "text",
    "status",
    "comment",
    "next_ids",
    "subtasks",
}


class TestFrozenShapes:
    """The success surface is byte-identical to the pre-durable-store format."""

    async def test_list_create_return_string_is_exact(self, engine):
        tools = _build_tools(_make_manager(_persistent(engine)))

        result = await tools["todo_list_create"].coroutine(items=["A", "B"])

        assert result == "\u2705 Todo list created with 2 items:\n[0] \u25cb A\n[1] \u25cb B"

    async def test_graph_create_return_string_and_seven_key_schema(self, engine):
        store = _persistent(engine)
        tools = _build_tools(_make_manager(store))

        result = await tools["todo_graph_create"].coroutine(
            nodes=[
                {"id": "n-a", "text": "A"},
                {"id": "n-b", "text": "B"},
            ],
            edges=[{"from": "n-a", "to": "n-b"}],
        )

        assert result == "\u2705 Todo graph created with 2 nodes:\n[0] \u25cb A\n[1] \u25cb B"
        graph = store.get_graph(INSTANCE_ID)
        assert set(graph) == {"nodes", "edges"}
        assert graph["edges"] == [{"from": "n-a", "to": "n-b"}]
        for node in graph["nodes"]:
            assert set(node) == SEVEN_KEYS

    async def test_view_return_string_is_exact(self, engine):
        store = _persistent(engine)
        store.create(INSTANCE_ID, ["A", "B"])
        tools = _build_tools(_make_manager(store))

        result = await tools["todo_view"].coroutine()

        assert result == "\U0001f4cb Current todo graph:\n[0] \u25cb A\n[1] \u25cb B"

    async def test_clear_return_string_is_exact(self, engine):
        tools = _build_tools(_make_manager(_persistent(engine)))

        result = await tools["todo_clear"].coroutine()

        assert result == "\U0001f5d1\ufe0f Todo graph cleared."


# =============================================================================
# 5. Mutations persist BEFORE the ack
# =============================================================================


class TestCommittedBeforeAck:
    """After a mutating tool returns, a fresh manager already sees the change."""

    async def test_every_mutation_is_visible_to_a_fresh_manager_after_ack(
        self, engine
    ):
        repo = _RecordingRepo(engine)
        store = _persistent(engine, repo)
        tools = _build_tools(_make_manager(store))
        fresh = lambda: _persistent(engine)  # noqa: E731 — fresh RAM each check

        await tools["todo_list_create"].coroutine(items=["A", "B"])
        assert [n["text"] for n in fresh().get_all(INSTANCE_ID)] == ["A", "B"]

        await tools["todo_list_update"].coroutine(index=0, status="done")
        assert fresh().get_all(INSTANCE_ID)[0]["status"] == "done"

        await tools["todo_graph_create"].coroutine(
            nodes=[
                {"id": "n-a", "text": "A"},
                {"id": "n-b", "text": "B"},
            ]
        )
        assert len(fresh().get_all(INSTANCE_ID)) == 2

        await tools["todo_graph_add_edge"].coroutine(from_id="n-a", to_id="n-b")
        edges = fresh().get_graph(INSTANCE_ID)["edges"]
        assert {"from": "n-a", "to": "n-b"} in edges

        await tools["todo_graph_update"].coroutine(node_id="n-b", status="done")
        node_b = [n for n in fresh().get_all(INSTANCE_ID) if n["id"] == "n-b"][0]
        assert node_b["status"] == "done"

        added = await tools["todo_graph_add_subtask"].coroutine(
            node_id="n-a", list=["child"]
        )
        subtask_id = fresh().get_all(INSTANCE_ID)[0]["subtasks"][0]["id"]
        assert subtask_id in added

        await tools["todo_graph_update_subtask"].coroutine(
            node_id="n-a", subtask_id=subtask_id, status="done"
        )
        sub = fresh().get_all(INSTANCE_ID)[0]["subtasks"][0]
        assert sub["status"] == "done"

        await tools["todo_graph_remove_subtask"].coroutine(
            node_id="n-a", subtask_id=subtask_id
        )
        assert fresh().get_all(INSTANCE_ID)[0]["subtasks"] == []

        await tools["todo_graph_remove_edge"].coroutine(from_id="n-a", to_id="n-b")
        assert fresh().get_graph(INSTANCE_ID)["edges"] == []

        await tools["todo_clear"].coroutine()
        assert fresh().get_all(INSTANCE_ID) == []

        # And every repository call that backed those acks ran off-loop.
        assert repo.threads
        assert all(name.startswith("db-offload") for name in repo.threads)
