"""Unit tests for ``daemon.services.todo_store.PersistentTodoManager``
(todo-store-core module).

The durable wrapper contract, exercised on in-memory / file-backed
SQLite (``StaticPool`` where sharing matters):

  1. **Restart rehydration** — a fresh manager over the SAME engine
     (and, one leg further, a fresh engine over the same file) reads
     the committed graph back: get_all/get_graph identical to
     pre-restart, including statuses, comments and subtasks.
  2. **Two-writer in-process concurrency** — two managers over one
     engine, threaded mutations: no lost update, no corruption, final
     state reflects both writers where the ops are logically
     compatible (append-only adds).
  3. **Forced conflict path** — a real foreign writer (raw repo save)
     behind the manager's back: the CAS loss retries ONCE, re-applies
     onto the fresh committed state and SUCCEEDS; a double conflict
     raises ``TodoStoreConflictError``.
  4. **Fail loud** — a DB failure raises ``TodoStoreUnavailableError``,
     the RAM cache is invalidated, and a later read with a working
     store reloads from the DB — never an empty list silently.
  5. **No-op calls commit nothing** — version unchanged.
  6. **clear** — deletes the durable row (a fresh manager sees empty),
     is idempotent, and clears a row the manager never saw.
  7. **API-completeness pin** — every public method of
     ``TodoGraphManager`` (minus the ``install_snapshot`` storage
     seam) exists on the wrapper with the SAME signature.
  8. **Bare manager regression** — a bare ``TodoGraphManager`` (no
     store) stays in-memory.
"""

from __future__ import annotations

import inspect
import threading

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

from daemon.repositories.todo_graph.models import InstanceTodoGraph
from daemon.repositories.todo_graph.repository import (
    TodoGraphConflictError,
    TodoGraphRepository,
)
from daemon.services.todo_manager import TodoGraphManager, TodoManager
from daemon.services.todo_store import (
    PersistentTodoManager,
    TodoStoreConflictError,
    TodoStoreUnavailableError,
)


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(eng)
    return eng


def _seeded_graph(mgr: PersistentTodoManager, instance_id: str) -> list[dict]:
    """Build a graph exercising statuses, comments, edges and subtasks."""
    mgr.create(instance_id, ["alpha", "beta", "gamma"])
    alpha = mgr.get_all(instance_id)[0]["id"]
    mgr.update(instance_id, alpha, "done")
    mgr.set_comment(instance_id, alpha, "high priority follow-up")
    mgr.add_subtask(instance_id, mgr.get_all(instance_id)[1]["id"], "check edge cases")
    mgr.update_subtask(
        instance_id,
        mgr.get_all(instance_id)[1]["id"],
        mgr.get_all(instance_id)[1]["subtasks"][0]["id"],
        "done",
    )
    return mgr.get_all(instance_id)


# =============================================================================
# 1. Restart rehydration
# ==============================================================================


class TestRestartRehydration:
    def test_fresh_manager_over_the_same_engine_reads_the_graph_back(self, engine):
        """The 'restart' seam: fresh wrapper + fresh inner RAM, same
        engine — the committed state must come back verbatim."""
        inst = "inst-rehydrate"
        mgr_a = PersistentTodoManager(TodoManager(), TodoGraphRepository(engine))
        seeded = _seeded_graph(mgr_a, inst)
        graph_before = mgr_a.get_graph(inst)

        mgr_b = PersistentTodoManager(TodoManager(), TodoGraphRepository(engine))
        assert mgr_b.get_all(inst) == seeded
        assert mgr_b.get_graph(inst) == graph_before
        alpha = mgr_b.get_all(inst)[0]
        assert alpha["status"] == "done"
        assert alpha["comment"] == "high priority follow-up"
        assert mgr_b.get_all(inst)[1]["subtasks"] == [
            {"id": mgr_b.get_all(inst)[1]["subtasks"][0]["id"],
             "text": "check edge cases",
             "status": "done"},
        ]

    def test_fresh_engine_over_the_same_file_reads_the_graph_back(self, tmp_path):
        """The stronger restart leg: a brand-new engine over the same
        SQLite file (the actual daemon-restart shape)."""
        db_path = tmp_path / "todo_store.db"
        eng1 = create_engine(f"sqlite:///{db_path}")
        SQLModel.metadata.create_all(eng1)
        mgr_a = PersistentTodoManager(TodoManager(), TodoGraphRepository(eng1))
        seeded = _seeded_graph(mgr_a, "inst-file")
        graph_before = mgr_a.get_graph("inst-file")
        eng1.dispose()

        eng2 = create_engine(f"sqlite:///{db_path}")
        SQLModel.metadata.create_all(eng2)
        mgr_b = PersistentTodoManager(TodoManager(), TodoGraphRepository(eng2))
        assert mgr_b.get_all("inst-file") == seeded
        assert mgr_b.get_graph("inst-file") == graph_before
        eng2.dispose()

    def test_absent_row_rehydrates_as_loaded_empty(self, engine):
        """A never-seen instance loads as loaded-empty (version 0) —
        reads return [] without touching a committed graph that does
        not exist."""
        mgr = PersistentTodoManager(TodoManager(), TodoGraphRepository(engine))
        assert mgr.get_all("inst-never") == []
        assert mgr.get_graph("inst-never") == {"nodes": [], "edges": []}


# =============================================================================
# 2. Two-writer in-process concurrency
# ==============================================================================


class TestTwoWriterConcurrency:
    def test_threaded_adds_from_two_managers_no_lost_update(self, engine):
        """Two managers over ONE engine, threaded append-only adds: no
        lost update, no corruption — every successful logical add lands
        exactly once."""
        inst = "inst-race"
        repo = TodoGraphRepository(engine)
        mgr_a = PersistentTodoManager(TodoManager(), repo)
        mgr_b = PersistentTodoManager(TodoManager(), repo)
        mgr_a.create(inst, ["seed-1", "seed-2"])
        # Warm BOTH caches at the same committed version.
        assert len(mgr_b.get_all(inst)) == 2

        per_writer = 8
        errors: list[str] = []

        def _worker(mgr: PersistentTodoManager, tag: str) -> None:
            for i in range(per_writer):
                for attempt in range(10):
                    try:
                        mgr.add_node(inst, f"{tag}-node-{i}")
                        break
                    except TodoStoreConflictError:
                        if attempt == 9:
                            errors.append(f"{tag}-{i}: conflict exhausted")
                        continue
                else:  # pragma: no cover - defensive
                    errors.append(f"{tag}-{i}: retry loop exhausted")

        threads = [
            threading.Thread(target=_worker, args=(mgr_a, "a")),
            threading.Thread(target=_worker, args=(mgr_b, "b")),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []
        # The DB is the source of truth: read the FINAL state through a
        # FRESH manager (cold cache → loads the committed graph). Each
        # racing manager's own RAM view only reflects its own last CAS
        # sync — that is the in-process cache contract, not a defect.
        fresh = PersistentTodoManager(TodoManager(), repo)
        final = fresh.get_all(inst)
        assert len(final) == 2 + per_writer * 2, (
            "no lost update: every logical add must land exactly once"
        )
        ids = [n["id"] for n in final]
        assert len(ids) == len(set(ids)), "no corruption: node ids must be unique"
        assert all(n["status"] == "pending" for n in final)
        # Both writers' nodes are present in the committed state
        # (logically compatible append-only ops).
        texts = [n["text"] for n in final]
        assert all(f"a-node-{i}" in texts for i in range(per_writer))
        assert all(f"b-node-{i}" in texts for i in range(per_writer))
        # Each manager's own RAM view is coherent with a committed
        # state that contains everything IT wrote.
        assert all(
            any(n["text"] == f"a-node-{i}" for n in mgr_a.get_all(inst))
            for i in range(per_writer)
        )
        assert all(
            any(n["text"] == f"b-node-{i}" for n in mgr_b.get_all(inst))
            for i in range(per_writer)
        )


# =============================================================================
# 3. Forced conflict path
# ==============================================================================


class TestForcedConflictPath:
    def test_real_foreign_writer_conflict_retries_once_and_succeeds(self, engine):
        """A raw repo save (foreign writer) bumps the version behind the
        manager's back; the manager's next mutation loses the CAS once,
        re-applies onto the FRESH committed state and succeeds — both
        the foreign node and the mutation's node are present."""
        inst = "inst-foreign"
        repo = TodoGraphRepository(engine)
        mgr = PersistentTodoManager(TodoManager(), repo)
        seeded = mgr.create(inst, ["alpha", "beta"])
        assert len(mgr.get_all(inst)) == 2

        # Foreign writer: append its own node directly at the current
        # committed version (bypassing the manager).
        foreign_nodes = [
            dict(node, id=f"n-foreign-{i}") for i, node in enumerate(seeded)
        ] + [{"id": "n-foreign-new", "text": "foreign", "status": "pending"}]
        foreign_version = repo.save(inst, foreign_nodes, 1)
        assert foreign_version == 2

        # The manager still believes version 1 (stale cache).
        added = mgr.add_node(inst, "mine")
        final = mgr.get_all(inst)
        texts = [n["text"] for n in final]
        assert len(final) == 4, "retry-once must re-apply onto the fresh state"
        assert "foreign" in texts, "the foreign writer's committed node survives"
        assert added["text"] in texts, "the retried mutation lands exactly once"
        _, version = repo.load(inst)
        assert version == 3

    def test_double_conflict_raises_todo_store_conflict(self, engine):
        """A store that conflicts on EVERY save: the mutation fails
        loud with ``TodoStoreConflictError`` after the single retry,
        and the committed state is untouched."""
        inst = "inst-double"
        real = TodoGraphRepository(engine)
        mgr = PersistentTodoManager(TodoManager(), real)
        mgr.create(inst, ["alpha"])

        class _AlwaysConflict:
            def load(self, instance_id):
                return real.load(instance_id)

            def save(self, *args, **kwargs):
                raise TodoGraphConflictError("simulated persistent CAS loser")

            def delete(self, *args, **kwargs):
                return real.delete(*args, **kwargs)

        failing = PersistentTodoManager(TodoManager(), _AlwaysConflict())
        with pytest.raises(TodoStoreConflictError):
            failing.add_node(inst, "never-lands")
        # The cache was invalidated: a fresh read reloads the committed
        # state — the failed mutation is nowhere in it.
        assert [n["text"] for n in mgr.get_all(inst)] == ["alpha"]
        _, version = real.load(inst)
        assert version == 1


# =============================================================================
# 4. Fail loud (no memory-only fallback)
# ==============================================================================


class _FlakyRepo:
    """Delegates to a real repo; injects a configurable number of
    OperationalError failures on load/save (test double)."""

    def __init__(self, real: TodoGraphRepository):
        self._real = real
        self.fail_loads = 0
        self.fail_saves = 0

    def _boom(self) -> OperationalError:
        return OperationalError("SELECT 1", {}, Exception("db down"))

    def load(self, instance_id):
        if self.fail_loads > 0:
            self.fail_loads -= 1
            raise self._boom()
        return self._real.load(instance_id)

    def save(self, *args, **kwargs):
        if self.fail_saves > 0:
            self.fail_saves -= 1
            raise self._boom()
        return self._real.save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.fail_saves > 0:
            self.fail_saves -= 1
            raise self._boom()
        return self._real.delete(*args, **kwargs)


class TestFailLoud:
    def test_load_failure_raises_unavailable_not_empty(self, engine):
        """A DB failure on a cache miss fails LOUD — it never silently
        serves an empty list for an instance that has committed state."""
        real = TodoGraphRepository(engine)
        writer = PersistentTodoManager(TodoManager(), real)
        writer.create("inst-1", ["alpha"])
        flaky = _FlakyRepo(real)
        flaky.fail_loads = 1
        reader = PersistentTodoManager(TodoManager(), flaky)
        with pytest.raises(TodoStoreUnavailableError):
            reader.get_all("inst-1")
        # Once the store works again, the SAME reader reloads from the
        # DB and serves the committed graph (not empty).
        assert [n["text"] for n in reader.get_all("inst-1")] == ["alpha"]

    def test_save_failure_invalidates_cache_and_never_acks(self, engine):
        """A failed CAS save raises Unavailable, the RAM change is
        dropped (cache invalidated), and the next read serves the
        committed pre-mutation state — committed-before-ack."""
        real = TodoGraphRepository(engine)
        flaky = _FlakyRepo(real)
        mgr = PersistentTodoManager(TodoManager(), flaky)
        mgr.create("inst-1", ["alpha"])
        flaky.fail_saves = 1
        with pytest.raises(TodoStoreUnavailableError):
            mgr.add_node("inst-1", "never-committed")
        # The store now works; the read must show the COMMITTED state
        # (the unacknowledged mutation was discarded, not served stale).
        nodes = mgr.get_all("inst-1")
        assert [n["text"] for n in nodes] == ["alpha"]
        _, version = real.load("inst-1")
        assert version == 1

    def test_committed_before_ack_visible_to_a_raw_repo_read(self, engine):
        """The ack point: by the time a mutation returns, a RAW repo
        read (bypassing the manager) already sees the commit."""
        real = TodoGraphRepository(engine)
        mgr = PersistentTodoManager(TodoManager(), real)
        mgr.create("inst-1", ["alpha"])
        added = mgr.add_node("inst-1", "committed-now")
        loaded, version = real.load("inst-1")
        assert version == 2
        assert [n["text"] for n in loaded] == ["alpha", "committed-now"]
        assert added["text"] == "committed-now"


# =============================================================================
# 5. No-op calls commit nothing
# ==============================================================================


class TestNoopCommitsNothing:
    def test_invalid_status_commit_nothing(self, engine):
        real = TodoGraphRepository(engine)
        mgr = PersistentTodoManager(TodoManager(), real)
        node = mgr.create("inst-1", ["alpha"])[0]
        _, v0 = real.load("inst-1")
        assert mgr.update("inst-1", node["id"], "bogus-status") is None
        assert mgr.update("inst-1", "n-missing", "done") is None
        _, v1 = real.load("inst-1")
        assert v1 == v0

    def test_edge_noops_commit_nothing(self, engine):
        real = TodoGraphRepository(engine)
        mgr = PersistentTodoManager(TodoManager(), real)
        nodes = mgr.create("inst-1", ["alpha", "beta"])
        _, v0 = real.load("inst-1")
        # The seed create() builds a LINEAR chain, so alpha→beta already
        # exists: drop it first so the re-add is a real (committing) op.
        assert mgr.remove_edge("inst-1", nodes[0]["id"], nodes[1]["id"]) is not None
        _, v1 = real.load("inst-1")
        assert v1 == v0 + 1  # the remove committed
        mgr.add_edge("inst-1", nodes[0]["id"], nodes[1]["id"])
        _, v2 = real.load("inst-1")
        assert v2 == v1 + 1  # the (first) add committed
        mgr.add_edge("inst-1", nodes[0]["id"], nodes[1]["id"])  # duplicate no-op
        assert mgr.remove_edge("inst-1", nodes[0]["id"], "n-missing") is None
        _, v3 = real.load("inst-1")
        assert v3 == v2  # the no-ops bumped nothing

    def test_subtask_noop_commits_nothing(self, engine):
        real = TodoGraphRepository(engine)
        mgr = PersistentTodoManager(TodoManager(), real)
        node = mgr.create("inst-1", ["alpha"])[0]
        _, v0 = real.load("inst-1")
        assert mgr.update_subtask("inst-1", node["id"], "s-missing", "done") is None
        assert mgr.remove_subtask("inst-1", node["id"], "s-missing") is None
        assert mgr.add_subtask("inst-1", "n-missing", "text") is None
        _, v1 = real.load("inst-1")
        assert v1 == v0


# =============================================================================
# 6. clear deletes the durable row
# ==============================================================================


class TestClearDurableRow:
    def test_clear_deletes_the_durable_row_and_is_idempotent(self, engine):
        real = TodoGraphRepository(engine)
        mgr = PersistentTodoManager(TodoManager(), real)
        _seeded_graph(mgr, "inst-1")
        assert len(mgr.get_all("inst-1")) == 3

        mgr.clear("inst-1")
        assert real.load("inst-1") == (None, 0), "clear must delete the DB row"
        mgr.clear("inst-1")  # idempotent
        assert real.load("inst-1") == (None, 0)

        fresh = PersistentTodoManager(TodoManager(), real)
        assert fresh.get_all("inst-1") == []

    def test_clear_on_a_never_seen_instance_still_deletes_the_row(self, engine):
        """A row written by ANOTHER process: a fresh manager must load
        it at its real version first, then delete it."""
        real = TodoGraphRepository(engine)
        real.save("inst-fresh", [{"id": "n-1", "text": "x", "status": "pending"}], 0)
        mgr = PersistentTodoManager(TodoManager(), real)
        mgr.clear("inst-fresh")
        assert real.load("inst-fresh") == (None, 0)


# =============================================================================
# 7. API-completeness pin
# ==============================================================================


class TestApiCompleteness:
    #: The storage seam: consumed by the wrapper's rehydration path on
    #: the INNER engine. A raw pass-through on the wrapper would bypass
    #: the version bookkeeping, so it is intentionally not re-exposed.
    _STORAGE_SEAM = {"install_snapshot"}

    def _public_methods(self, cls: type) -> set[str]:
        return {
            name
            for name, member in inspect.getmembers(cls, inspect.isfunction)
            if not name.startswith("_")
        }

    def test_every_public_todo_method_is_covered_by_the_wrapper(self):
        inner_surface = self._public_methods(TodoGraphManager) - self._STORAGE_SEAM
        wrapper_surface = self._public_methods(PersistentTodoManager)
        missing = inner_surface - wrapper_surface
        assert not missing, f"wrapper is missing public methods: {sorted(missing)}"
        extra = wrapper_surface - inner_surface
        assert not extra, f"wrapper adds undocumented public methods: {sorted(extra)}"

    def test_signatures_match_one_to_one(self):
        inner_surface = self._public_methods(TodoGraphManager) - self._STORAGE_SEAM
        for name in sorted(inner_surface):
            inner_sig = inspect.signature(getattr(TodoGraphManager, name))
            wrapper_sig = inspect.signature(getattr(PersistentTodoManager, name))
            inner_params = list(inner_sig.parameters.values())[1:]  # drop self
            wrapper_params = list(wrapper_sig.parameters.values())[1:]
            assert [p.name for p in inner_params] == [p.name for p in wrapper_params], (
                f"signature drift on {name}"
            )
            assert [p.kind for p in inner_params] == [p.kind for p in wrapper_params], (
                f"parameter-kind drift on {name}"
            )
            assert [p.default for p in inner_params] == [
                p.default for p in wrapper_params
            ], f"default-value drift on {name}"

    def test_every_pinned_method_is_callable_on_an_instance(self, engine):
        inner_surface = self._public_methods(TodoGraphManager) - self._STORAGE_SEAM
        mgr = PersistentTodoManager(TodoManager(), TodoGraphRepository(engine))
        for name in sorted(inner_surface):
            assert callable(getattr(mgr, name))


# =============================================================================
# 8. Bare manager regression
# ==============================================================================


class TestBareManagerStaysInMemory:
    def test_bare_todo_graph_manager_needs_no_store(self):
        """No DB, no store: the pure in-memory engine still works
        (no regression from the durable tier)."""
        mgr = TodoGraphManager()
        created = mgr.create("inst-1", ["alpha", "beta"])
        assert [n["text"] for n in created] == ["alpha", "beta"]
        node_id = created[0]["id"]
        assert mgr.update("inst-1", node_id, "done")["todos"][0]["status"] == "done"
        assert mgr.get_all("inst-1")[0]["status"] == "done"
        mgr.clear("inst-1")
        assert mgr.get_all("inst-1") == []

    def test_bare_manager_install_snapshot_roundtrip(self):
        """The additive hook: install_snapshot rebuilds the graph from
        the frozen dicts (same shape, list order = insertion order)."""
        mgr = TodoGraphManager()
        seeded = mgr.create("inst-1", ["alpha", "beta"])
        mgr.update("inst-1", seeded[0]["id"], "in_progress")
        snapshot = mgr.get_all("inst-1")

        other = TodoGraphManager()
        other.install_snapshot("inst-2", snapshot)
        assert other.get_all("inst-2") == snapshot
        assert other.get_graph("inst-2") == mgr.get_graph("inst-1")
