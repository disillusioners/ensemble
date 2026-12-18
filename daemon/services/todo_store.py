"""Durable per-instance todo store — ``PersistentTodoManager`` (todo-store-core module).

Wraps the pure in-memory :class:`daemon.services.todo_manager.
TodoGraphManager` with the durable tier: every mutation is mirrored to
``instance_todo_graphs`` (via
:class:`daemon.repositories.todo_graph.repository.TodoGraphRepository`)
so the todo state survives a daemon restart.

CONTRACT:

* **DB is the source of truth.** The in-RAM ``TodoGraphManager`` is a
  cache. On any cache miss the committed DB state is loaded
  (``install_snapshot``) before the instance is served — a reader
  NEVER silently serves an empty graph when a committed one exists.
* **RAM is a cache coherent with committed state in-process.** After
  every acknowledged mutation, the in-RAM graph equals the committed
  DB graph and ``_versions[instance_id]`` equals the DB version the
  cache matches.
* **Committed-before-ack.** A mutation result is returned to the
  caller only AFTER the CAS save committed (the repository's
  ``session.commit()`` is the ack point). A save that did not commit
  invalidates the RAM cache, so a failed mutation is never visible to
  later reads.
* **Cross-process CAS prevents lost updates.** Every durable write is
  a guarded CAS on the ``version`` column (INSERT ... ON CONFLICT DO
  NOTHING for the first write; ``UPDATE ... WHERE version =
  expected`` afterwards). A writer that raced a concurrent committer
  gets :class:`TodoGraphConflictError`, re-loads the committed state,
  and retries the SAME logical mutation ONCE; a second consecutive
  conflict raises :class:`TodoStoreConflictError` (fail loud, never
  overwrite).
* **Fail loud on DB failure.** Any non-conflict DB failure raises
  :class:`TodoStoreUnavailableError` — there is NO memory-only
  fallback tier (a silent memory-only tier would re-create the
  lost-update window this store exists to close). The RAM cache is
  invalidated first, so the next access re-loads from the DB.
* **In-process per-instance serialization.** Each ``instance_id``
  owns one :class:`threading.RLock` (created lazily under a small
  meta lock, :attr:`_locks_guard`). Lock entries are NEVER popped
  while they may be held — this wrapper never pops them at all, so
  the entry set grows with the instance population (bounded by the
  instance count) and a held lock can never dangle.

Exceptions (module-level): :class:`TodoStoreError` (base),
:class:`TodoStoreUnavailableError` (DB unavailable — fail loud),
:class:`TodoStoreConflictError` (CAS lost twice in a row — a
concurrent writer keeps winning; the caller should surface it as a
conflict, never retry-loop).

The public surface is the SAME method set as ``TodoGraphManager`` with
1:1 signatures — every method delegates to the inner engine (no logic
re-implemented here). ``install_snapshot`` is deliberately NOT
re-exposed: it is the storage seam the wrapper itself consumes during
rehydration, and a raw pass-through would bypass the version
bookkeeping.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from daemon.repositories.todo_graph.repository import (
    TodoGraphConflictError,
    TodoGraphRepository,
)
from daemon.services.todo_manager import TodoGraphManager


class TodoStoreError(Exception):
    """Base class for durable todo-store failures."""


class TodoStoreUnavailableError(TodoStoreError):
    """The durable tier is unavailable (DB failure) — fail loud.

    Raised instead of silently serving/degrading to memory-only state.
    The RAM cache has been invalidated; the next access re-loads from
    the DB once it is reachable again.
    """


class TodoStoreConflictError(TodoStoreError):
    """The optimistic-concurrency CAS lost twice in a row.

    A concurrent writer committed between this writer's re-load and
    its retry save. The RAM cache has been invalidated; the caller
    should surface the conflict (the mutation was NOT applied to the
    committed state).
    """


class PersistentTodoManager:
    """Durable wrapper around :class:`TodoGraphManager`.

    Exposes the SAME public method surface as ``TodoGraphManager``
    (1:1 signatures, delegate-to-inner — the wrapper owns durability,
    the inner engine owns DAG semantics). Mutators go through
    :meth:`_mutate` (apply → compare → CAS save → version bump);
    readers rehydrate on a cache miss and serve from RAM.
    """

    def __init__(self, inner: TodoGraphManager, store: TodoGraphRepository):
        """Initialize the durable wrapper.

        Args:
            inner: The pure in-memory engine (RAM cache + DAG
                semantics). Typically a fresh ``TodoManager()``.
            store: The durable repository (``instance_todo_graphs``).
        """
        self._inner = inner
        self._store = store
        # instance_id -> DB version the RAM cache currently matches.
        # PRESENCE in this dict means "loaded": the RAM graph for the
        # instance is coherent with the committed DB state at that
        # version. Absent row at load time => recorded as version 0
        # (loaded-empty).
        self._versions: dict[str, int] = {}
        # Per-instance serialization. Entries are never popped while
        # they may be held — this wrapper never pops them at all.
        self._locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()

    # ------------------------------------------------------------------
    # Locking + cache state
    # ------------------------------------------------------------------

    def _instance_lock(self, instance_id: str) -> threading.RLock:
        """The per-instance lock — created lazily under the meta guard.

        Args:
            instance_id: Owning instance identifier.

        Returns:
            The stable :class:`threading.RLock` for the instance.
        """
        with self._locks_guard:
            lock = self._locks.get(instance_id)
            if lock is None:
                lock = threading.RLock()
                self._locks[instance_id] = lock
            return lock

    def _invalidate(self, instance_id: str) -> None:
        """Drop the RAM cache for the instance (DB untouched).

        Args:
            instance_id: Owning instance identifier.
        """
        self._inner.clear(instance_id)
        self._versions.pop(instance_id, None)

    def _ensure_loaded(self, instance_id: str) -> None:
        """Load the committed DB state into RAM on a cache miss.

        MUST be called with the per-instance lock held (callers
        serialize through :meth:`_instance_lock` first).

        Args:
            instance_id: Owning instance identifier.

        Raises:
            TodoStoreUnavailableError: The load failed — never silently
                serve empty when a committed graph may exist.
        """
        if instance_id in self._versions:
            return
        try:
            nodes, version = self._store.load(instance_id)
        except Exception as exc:
            raise TodoStoreUnavailableError(
                f"todo store load failed for instance {instance_id!r}: {exc}"
            ) from exc
        if nodes is not None:
            self._inner.install_snapshot(instance_id, nodes)
        # Absent row => loaded-empty at version 0 (no install needed).
        self._versions[instance_id] = version

    # ------------------------------------------------------------------
    # Mutation path
    # ------------------------------------------------------------------

    def _mutate(
        self,
        instance_id: str,
        fn: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Apply ``fn`` to the RAM graph and durably CAS-commit it.

        The mutation is applied to the inner engine first (it owns all
        DAG validation); if the serialized state did not change
        (invalid status, missing node, rejected cycle, already-present
        edge — every inner no-op), NOTHING is written and NO version
        bumps. A changed state is CAS-saved with the cached version;
        a CAS loss re-loads the committed state and retries the SAME
        logical mutation ONCE.

        Args:
            instance_id: Owning instance identifier.
            fn: Bound inner method; called as ``fn(instance_id,
                *args, **kwargs)``.
            *args: Positional arguments for ``fn``.
            **kwargs: Keyword arguments for ``fn``.

        Returns:
            Whatever ``fn`` returned.

        Raises:
            TodoStoreConflictError: The CAS lost twice in a row.
            TodoStoreUnavailableError: The durable tier failed
                (non-conflict DB error) — the RAM cache is invalidated
                and the mutation is NOT acknowledged.
        """
        for attempt in range(2):
            with self._instance_lock(instance_id):
                self._ensure_loaded(instance_id)
                before = self._inner.get_all(instance_id)
                try:
                    result = fn(instance_id, *args, **kwargs)
                except BaseException:
                    # The mutation may have partially applied — drop the
                    # RAM cache so no uncommitted state survives a
                    # failed call, then propagate untouched.
                    self._invalidate(instance_id)
                    raise
                after = self._inner.get_all(instance_id)
                if after == before:
                    # No-op (invalid status / missing node / rejected
                    # cycle / already-present edge): NO write, NO
                    # version bump — the committed state is unchanged.
                    return result
                try:
                    new_v = self._store.save(
                        instance_id, after, self._versions[instance_id]
                    )
                except TodoGraphConflictError as exc:
                    # A concurrent writer committed first: drop the RAM
                    # cache, re-load the committed state, and re-apply
                    # the SAME logical mutation onto it — ONCE.
                    self._invalidate(instance_id)
                    if attempt == 1:
                        raise TodoStoreConflictError(
                            f"todo store CAS lost twice for instance "
                            f"{instance_id!r}: a concurrent writer keeps "
                            f"committing ahead of this mutation"
                        ) from exc
                    continue
                except TodoStoreError:
                    self._invalidate(instance_id)
                    raise
                except Exception as exc:
                    self._invalidate(instance_id)
                    raise TodoStoreUnavailableError(
                        f"todo store save failed for instance "
                        f"{instance_id!r}: {exc}"
                    ) from exc
                # Commit acknowledged: RAM cache now matches the DB at
                # ``new_v``.
                self._versions[instance_id] = new_v
                return result
        # Unreachable (the loop returns or raises on every path); kept
        # for exhaustiveness.
        raise TodoStoreUnavailableError(
            f"todo store mutation loop exhausted for instance {instance_id!r}"
        )

    # ------------------------------------------------------------------
    # Public creation API (delegates to inner)
    # ------------------------------------------------------------------

    def create(self, instance_id: str, items: list[str]) -> list[dict]:
        """Backward-compatible create: flat list → linear chain DAG (durable)."""
        return self._mutate(instance_id, self._inner.create, items)

    def create_graph(
        self,
        instance_id: str,
        nodes: list[dict],
        edges: list[dict],
    ) -> list[dict]:
        """Create a graph from explicit nodes + edges (durable)."""
        return self._mutate(instance_id, self._inner.create_graph, nodes, edges)

    # ------------------------------------------------------------------
    # Public status/comment API (delegates to inner)
    # ------------------------------------------------------------------

    def update(
        self,
        instance_id: str,
        node_id: str,
        status: str,
    ) -> dict | None:
        """Update the status of a single node (durable)."""
        return self._mutate(instance_id, self._inner.update, node_id, status)

    def update_by_index(
        self,
        instance_id: str,
        index: int,
        status: str,
    ) -> dict | None:
        """Backward-compat index shim for :meth:`update` (durable)."""
        return self._mutate(instance_id, self._inner.update_by_index, index, status)

    def set_comment(
        self,
        instance_id: str,
        node_id: str,
        comment: str,
    ) -> dict:
        """Set the comment on a node (durable)."""
        return self._mutate(instance_id, self._inner.set_comment, node_id, comment)

    def set_comment_by_index(
        self,
        instance_id: str,
        index: int,
        comment: str,
    ) -> dict:
        """Backward-compat index shim for :meth:`set_comment` (durable)."""
        return self._mutate(
            instance_id, self._inner.set_comment_by_index, index, comment
        )

    # ------------------------------------------------------------------
    # Public graph-mutation API (delegates to inner)
    # ------------------------------------------------------------------

    def add_node(
        self,
        instance_id: str,
        text: str,
        next_ids: list[str] | None = None,
        subtasks: list[dict] | None = None,
    ) -> dict:
        """Add a single node to an existing graph (durable)."""
        return self._mutate(
            instance_id,
            self._inner.add_node,
            text,
            next_ids=next_ids,
            subtasks=subtasks,
        )

    def remove_node(
        self,
        instance_id: str,
        node_id: str,
    ) -> dict | None:
        """Remove a node and clean up all inbound + outbound edges (durable)."""
        return self._mutate(instance_id, self._inner.remove_node, node_id)

    def add_edge(
        self,
        instance_id: str,
        from_id: str,
        to_id: str,
    ) -> dict | None:
        """Add a directed edge ``from_id → to_id`` (durable)."""
        return self._mutate(instance_id, self._inner.add_edge, from_id, to_id)

    def remove_edge(
        self,
        instance_id: str,
        from_id: str,
        to_id: str,
    ) -> dict | None:
        """Remove a directed edge ``from_id → to_id`` (durable)."""
        return self._mutate(instance_id, self._inner.remove_edge, from_id, to_id)

    def add_subtask(
        self,
        instance_id: str,
        node_id: str,
        text: str,
    ) -> dict | None:
        """Append a sub-task to an existing node's checklist (durable)."""
        return self._mutate(instance_id, self._inner.add_subtask, node_id, text)

    def add_subtasks(
        self,
        instance_id: str,
        node_id: str,
        texts: list[str],
    ) -> dict | None:
        """Append multiple sub-tasks atomically (durable)."""
        return self._mutate(instance_id, self._inner.add_subtasks, node_id, texts)

    def update_subtask(
        self,
        instance_id: str,
        node_id: str,
        subtask_id: str,
        status: str,
        auto_complete: bool = False,
    ) -> dict | None:
        """Update a sub-task's status, with optional parent auto-completion (durable)."""
        return self._mutate(
            instance_id,
            self._inner.update_subtask,
            node_id,
            subtask_id,
            status,
            auto_complete=auto_complete,
        )

    def remove_subtask(
        self,
        instance_id: str,
        node_id: str,
        subtask_id: str,
    ) -> dict | None:
        """Remove a sub-task from a node's checklist (durable)."""
        return self._mutate(
            instance_id, self._inner.remove_subtask, node_id, subtask_id
        )

    def clear(self, instance_id: str) -> None:
        """Drop the instance's graph entirely — RAM AND the durable row.

        Deletes the DB row CAS-style (with the same retry-once-on-
        conflict / invalidate-on-failure discipline as mutations). On
        success the instance is recorded as loaded-empty (version 0).
        An instance never seen before still deletes any DB row: it is
        loaded at its real version first.
        """
        for attempt in range(2):
            with self._instance_lock(instance_id):
                self._ensure_loaded(instance_id)
                self._inner.clear(instance_id)
                try:
                    self._store.delete(instance_id, self._versions[instance_id])
                except TodoGraphConflictError as exc:
                    self._invalidate(instance_id)
                    if attempt == 1:
                        raise TodoStoreConflictError(
                            f"todo store clear CAS lost twice for instance "
                            f"{instance_id!r}: a concurrent writer keeps "
                            f"committing ahead of the delete"
                        ) from exc
                    continue
                except TodoStoreError:
                    self._invalidate(instance_id)
                    raise
                except Exception as exc:
                    self._invalidate(instance_id)
                    raise TodoStoreUnavailableError(
                        f"todo store delete failed for instance "
                        f"{instance_id!r}: {exc}"
                    ) from exc
                self._versions[instance_id] = 0
                return

    # ------------------------------------------------------------------
    # Public read API (cache-miss rehydration)
    # ------------------------------------------------------------------

    def get_all(self, instance_id: str) -> list[dict]:
        """Return the instance's current nodes (frozen seven-key schema)."""
        with self._instance_lock(instance_id):
            self._ensure_loaded(instance_id)
            return self._inner.get_all(instance_id)

    def get_graph(self, instance_id: str) -> dict:
        """Return the graph as ``{nodes: [...], edges: [...]}`` (durable)."""
        with self._instance_lock(instance_id):
            self._ensure_loaded(instance_id)
            return self._inner.get_graph(instance_id)
