"""PHASE 8 — the ``/new`` race + the end-to-end property (plan §2, §10.2 P-3/P-13/P-14).

Assignment (§10.4): P-14 (the concurrent ``/new``), the swallowed-terminate
path (P-13), the mapping delete/terminate order, and **P-3** — ``/new``
end-to-end, INCLUDING the restart leg (the durable record is what survives
the restart).

Lane: SQLite (in-memory, plus ONE file-backed engine for the restart leg);
NO NETWORK, NO DAEMON BOOT.
Base leg: every test imports its supersession symbol inside the test body →
RED (ImportError) on the base export.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from sqlmodel import Session

from tests.unit._supersession_testkit import (
    count_rows,
    instance_status,
    make_engine,
    make_manager,
    seed_instance,
    supersession_rows,
)


def _registry(engine, *, spawn_log: list[str] | None = None):
    """A ``SourceRegistry`` with only the seams the choreography reads."""
    from daemon.repositories.source.repository import SQLModelSourceRepository
    from daemon.sources.registry import SourceRegistry

    registry = SourceRegistry.__new__(SourceRegistry)
    registry._source_repo = SQLModelSourceRepository(engine)
    registry._manager = _manager_with_spawn(engine, spawn_log)
    registry.get = lambda source_id: _Adapter()
    return registry


class _Adapter:
    source_type = "discord"


def _manager_with_spawn(engine, spawn_log: list[str] | None = None):
    from daemon.repositories.instance.models import Instance

    manager = make_manager(engine)

    async def _spawn_instance_with_mcp(
        *, instance_id, agent_id, source_type=None, dispatch_intent=None
    ):
        if spawn_log is not None:
            spawn_log.append(instance_id)
        with Session(engine) as session:
            session.add(
                Instance(
                    instance_id=instance_id,
                    agent_id=agent_id,
                    agent_name=agent_id,
                    agent_dir=f"/tmp/{agent_id}",
                    parent_id=None,
                    status="idle",
                    version=1,
                    instance_metadata={"source_type": source_type},
                )
            )
            session.commit()
        return instance_id

    manager.spawn_instance_with_mcp = _spawn_instance_with_mcp
    return manager


@pytest.fixture(autouse=True)
def _agent_registry(monkeypatch):
    """The mapper's mint resolves the agent id through the global registry;
    the unit lane supplies a one-entry double."""

    class _Meta:
        pass

    class _Registry:
        def resolve_to_id(self, agent_id):
            return agent_id

        def get(self, agent_id):
            return _Meta()

    import daemon.sources.mapper as mapper_module

    monkeypatch.setattr(mapper_module, "get_registry", lambda: _Registry())


def _seed_binding(engine, *, instance_id, source_id="src-1", external_user_id="user-1"):
    from daemon.repositories.source.models import InstanceMapping

    with Session(engine) as session:
        session.add(
            InstanceMapping(
                mapping_id=f"map-{source_id}",
                source_id=source_id,
                external_user_id=external_user_id,
                agent_instance_id=instance_id,
                agent_id="leader",
                agent_dir="/tmp/leader",
                mapping_metadata={},
            )
        )
        session.commit()


class TestP3NewEndToEnd:
    async def test_the_binding_routes_only_to_the_successor_and_the_predecessor_is_fenced(self):
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )
        from daemon.repositories.source.repository import SQLModelSourceRepository

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        _seed_binding(engine, instance_id=predecessor)
        registry = _registry(engine)

        successor = await registry._supersede_chat_binding(
            source_id="src-1",
            external_user_id="user-1",
            predecessor_id=predecessor,
            agent_dir="leader",
            dispatch_intent={"kind": "none-by-design"},
        )

        assert successor and successor != predecessor
        mapping = SQLModelSourceRepository(engine).get_instance_mapping("src-1", "user-1")
        assert mapping.agent_instance_id == successor
        assert instance_status(engine, predecessor) == "terminated"

        # an event addressed to the predecessor produces NO turn
        with pytest.raises(SupersededTargetRefused):
            refuse_if_superseded(
                instance_id=predecessor,
                site="post-/new",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
            )
        # …and the successor is NOT fenced
        assert (
            refuse_if_superseded(
                instance_id=successor,
                site="post-/new",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
            )
            is None
        )

    async def test_the_fence_survives_a_daemon_restart(self, tmp_path: Path):
        """P-3's restart leg — the RECORD is durable, so a fresh process
        (a NEW engine over the SAME file) still refuses the predecessor."""
        from sqlalchemy import create_engine
        from sqlmodel import SQLModel

        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        db_path = tmp_path / "restart.sqlite"
        engine = create_engine(f"sqlite:///{db_path}")
        SQLModel.metadata.create_all(engine)
        try:
            predecessor = seed_instance(engine, status="running")
            _seed_binding(engine, instance_id=predecessor)
            registry = _registry(engine)
            await registry._supersede_chat_binding(
                source_id="src-1",
                external_user_id="user-1",
                predecessor_id=predecessor,
                agent_dir="leader",
                dispatch_intent=None,
            )
        finally:
            engine.dispose()

        # ── "restart": a brand-new engine over the same file ──────────────
        restarted = create_engine(f"sqlite:///{db_path}")
        try:
            with pytest.raises(SupersededTargetRefused):
                refuse_if_superseded(
                    instance_id=predecessor,
                    site="after-restart",
                    surface="G1",
                    engine=restarted,
                    source="discord:user-1",
                    label="message enqueue",
                )
            assert instance_status(restarted, predecessor) == "terminated"
        finally:
            restarted.dispose()


class TestP14TheConcurrentNew:
    async def test_two_concurrent_acts_leave_exactly_one_tombstone(self):
        from sqlalchemy.exc import IntegrityError
        from daemon.services.supersession import run_supersession_act

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor_a = seed_instance(engine, status="idle")
        successor_b = seed_instance(engine, status="idle")

        async def _noop(_instance_id: str) -> None:
            await asyncio.sleep(0)

        async def _act(successor: str):
            return await run_supersession_act(
                predecessor_instance_id=predecessor,
                successor_instance_id=successor,
                binding_source_id="src-1",
                binding_external_user_id="user-1",
                engine=engine,
                terminate_fn=_noop,
                release_resolver=lambda _p: _async_list([]),
            )

        results = await asyncio.gather(
            _act(successor_a), _act(successor_b), return_exceptions=True
        )
        # the partial unique index makes two in-flight tombstones impossible
        failures = [r for r in results if isinstance(r, BaseException)]
        assert failures, "the loser must fail loudly (never overwrite)"
        assert any(isinstance(f, IntegrityError) for f in failures) or len(
            supersession_rows(engine, predecessor)
        ) == 1
        assert len(supersession_rows(engine, predecessor)) == 1

    async def test_the_second_new_joins_the_in_flight_record_and_mints_no_second_s(self):
        from daemon.repositories.source.repository import SQLModelSourceRepository

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        _seed_binding(engine, instance_id=predecessor)
        spawn_log: list[str] = []
        registry = _registry(engine, spawn_log=spawn_log)

        first = await registry._supersede_chat_binding(
            source_id="src-1",
            external_user_id="user-1",
            predecessor_id=predecessor,
            agent_dir="leader",
            dispatch_intent=None,
        )
        second = await registry._supersede_chat_binding(
            source_id="src-1",
            external_user_id="user-1",
            predecessor_id=predecessor,
            agent_dir="leader",
            dispatch_intent=None,
        )

        assert second == first, "the racing /new JOINS the record's successor"
        assert len(spawn_log) == 1, "a second successor must never be minted"
        assert len(supersession_rows(engine, predecessor)) == 1
        assert SQLModelSourceRepository(engine).get_instance_mapping(
            "src-1", "user-1"
        ).agent_instance_id == first

    async def test_the_fence_holds_for_both_predecessors(self):
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
            run_supersession_act,
        )

        engine = make_engine()
        p1 = seed_instance(engine, status="running")
        p2 = seed_instance(engine, status="running")
        s1 = seed_instance(engine, status="idle")
        s2 = seed_instance(engine, status="idle")

        async def _noop(_instance_id: str) -> None:
            return None

        for predecessor, successor in ((p1, s1), (p2, s2)):
            await run_supersession_act(
                predecessor_instance_id=predecessor,
                successor_instance_id=successor,
                binding_source_id="src-1",
                binding_external_user_id="user-1",
                engine=engine,
                terminate_fn=_noop,
                release_resolver=lambda _p: _async_list([]),
            )

        for predecessor in (p1, p2):
            with pytest.raises(SupersededTargetRefused):
                refuse_if_superseded(
                    instance_id=predecessor,
                    site="both-fenced",
                    surface="G1",
                    engine=engine,
                    source="discord:user-1",
                    label="message enqueue",
                )
        assert count_rows(engine, "instance_supersessions") == 2


class TestP13TheSwallowedTerminate:
    async def test_a_failed_terminate_leaves_the_binding_unrepointed_and_the_record_pending(self):
        """The order is RECORD → teardown → re-point: a teardown failure
        means the binding still names the (fenced) predecessor — never a
        silent re-point onto an un-terminated row."""
        from daemon.repositories.source.repository import SQLModelSourceRepository
        from daemon.services.supersession import run_supersession_act

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")
        _seed_binding(engine, instance_id=predecessor)

        async def _boom(_instance_id: str) -> None:
            raise RuntimeError("terminate swallowed (test double)")

        with pytest.raises(RuntimeError):
            await run_supersession_act(
                predecessor_instance_id=predecessor,
                successor_instance_id=successor,
                binding_source_id="src-1",
                binding_external_user_id="user-1",
                engine=engine,
                terminate_fn=_boom,
                repoint_fn=lambda: _async_bool(True),
                release_resolver=lambda _p: _async_list([]),
            )

        assert supersession_rows(engine, predecessor)[0].status == "pending"
        assert SQLModelSourceRepository(engine).get_instance_mapping(
            "src-1", "user-1"
        ).agent_instance_id == predecessor

    async def test_the_choreography_never_deletes_the_mapping(self):
        """The re-point is a CAS UPDATE, never a delete and never the
        wholesale upsert."""
        import ast
        from pathlib import Path

        source = Path("daemon/sources/registry.py").read_text()
        module = ast.parse(source)
        func = None
        for node in ast.walk(module):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "_supersede_chat_binding"
            ):
                func = node
        assert func is not None
        text = ast.unparse(func)
        assert "repoint_instance_mapping" in text
        assert "delete_instance_mapping" not in text
        assert "create_instance_mapping" not in text


async def _async_list(items):
    return list(items)


async def _async_bool(value: bool):
    return value
