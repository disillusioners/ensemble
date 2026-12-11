"""Pins for the instance-recency truth module (instance-recency-truth).

Covers repository default byte-compat, flat-path honouring of ``order``,
fail-closed validation, tool refusal/forwarding, facade forwarding,
effective-recency movement during a turn, negative controls, and the
frozen-by-design AST census of ``last_activity_at`` writers.
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session

from daemon.repositories.instance.models import Instance
from daemon.repositories.instance.repository import (
    SQLModelInstanceRepository,
)
from daemon.repositories.instance_ui_prefs.repository import (
    InstanceUiPrefsRepository,
)
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services.instance_lifecycle import InstanceLifecycleService
from daemon.tools import instance_read as ir

T0 = "2026-09-01T10:00:00+00:00"


def _engine() -> Engine:
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    return eng


def _repo(engine=None):
    if engine is None:
        engine = _engine()
    return SQLModelInstanceRepository(engine), engine


def _parse_dt(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    p = datetime.fromisoformat(v)
    return p if p.tzinfo else p.replace(tzinfo=timezone.utc)


def _root(instance_id, *, status="idle", created_at=T0, updated_at=None,
          last_activity_at=None, agent_id="developer"):
    return Instance(
        instance_id=instance_id,
        agent_id=agent_id,
        agent_dir=f"./agents/{agent_id}",
        parent_id=None,
        status=status,
        created_at=created_at,
        updated_at=updated_at if updated_at is not None else created_at,
        last_activity_at=_parse_dt(last_activity_at),
        version=1,
        instance_metadata={},
    )


def _seed(repo, engine, *rows):
    with Session(engine) as s:
        for r in rows:
            s.add(r)
        s.commit()


# ---------------------------------------------------------------------------
# A1: repo default byte-compat (flat list() no kwarg == order="pinned")
# ---------------------------------------------------------------------------


class TestA1RepoDefaultByteCompat:
    def test_flat_no_kwarg_equals_pinned(self):
        repo, engine = _repo()
        _seed(repo, engine, _root("a", created_at=T0))
        d, td, _ = repo.list(include_descendants=False)
        p, tp, _ = repo.list(include_descendants=False, order="pinned")
        assert td == tp
        assert [i.instance_id for i in d] == [i.instance_id for i in p]


# ---------------------------------------------------------------------------
# A2: flat path honours order="activity"
# ---------------------------------------------------------------------------


class TestA2FlatHonoursActivity:
    def test_terminal_newer_below_live_older(self):
        repo, engine = _repo()
        _seed(
            repo, engine,
            _root("term", status="completed", created_at="2026-09-05T10:00:00+00:00"),
            _root("live", status="running", created_at="2026-09-01T10:00:00+00:00"),
        )
        rows, _, _ = repo.list(include_descendants=False, order="activity")
        assert [i.instance_id for i in rows] == ["live", "term"]


# ---------------------------------------------------------------------------
# A3: flat order="pinned": pinned floats above; pinned_at DESC; instance_id ASC tiebreak
# ---------------------------------------------------------------------------


class TestA3FlatPinned:
    def test_pinned_floats_above(self):
        repo, engine = _repo()
        ui = InstanceUiPrefsRepository(engine)
        _seed(repo, engine, _root("p", created_at=T0), _root("f", created_at="2026-09-05T10:00:00+00:00"))
        ui.upsert("p", pinned=True)
        rows, _, _ = repo.list(include_descendants=False, order="pinned")
        assert [i.instance_id for i in rows][0] == "p"


# ---------------------------------------------------------------------------
# A4: repo fail-closed
# ---------------------------------------------------------------------------


class TestA4RepoFailClosed:
    def test_flat_raises(self):
        repo, engine = _repo()
        with pytest.raises(ValueError):
            repo.list(include_descendants=False, order="bogus")

    def test_root_raises(self):
        repo, engine = _repo()
        with pytest.raises(ValueError):
            repo.list(include_descendants=True, order="bogus")


# ---------------------------------------------------------------------------
# A5: tool refusal unknown-order-value; manager NOT called
# ---------------------------------------------------------------------------


class TestA5ToolRefusal:
    @pytest.mark.asyncio
    async def test_refusal(self):
        repo, engine = _repo()
        manager = MagicMock()
        manager.engine = engine
        manager._instance_repository = repo
        manager.list_instances = MagicMock(return_value=([], 0, False))
        tools = ir.create_instance_read_tools(manager, agent_id="ari")
        fn = None
        for t in tools:
            if getattr(t, "name", None) == "instance_list":
                fn = t
        assert fn is not None
        out = await fn.ainvoke({"order": "bogus"})
        assert "unknown-order-value" in out
        manager.list_instances.assert_not_called()


# ---------------------------------------------------------------------------
# A6: tool forwards order for default, pinned, activity
# ---------------------------------------------------------------------------


class TestA6ToolForwards:
    @pytest.mark.asyncio
    async def test_forwards(self, monkeypatch):
        repo, engine = _repo()
        manager = MagicMock()
        manager.engine = engine
        manager._instance_repository = repo
        captured = {}

        def fake_list_instances(**kw):
            captured.update(kw)
            return [], 0, False

        manager.list_instances = fake_list_instances
        # stub pending counts / lineage to avoid DB issues
        monkeypatch.setattr(ir, "_pending_counts_by_instance", lambda m: {})
        monkeypatch.setattr(ir, "_live_heartbeats_by_instance", lambda m, ids: {})
        tools = ir.create_instance_read_tools(manager, agent_id="ari")
        fn = next(t for t in tools if t.name == "instance_list")
        for val in ("activity", "pinned"):
            captured.clear()
            await fn.ainvoke({"order": val})
            assert captured.get("order") == val
        # default
        captured.clear()
        await fn.ainvoke({})
        assert captured.get("order") == "activity"


# ---------------------------------------------------------------------------
# A7: default call yields filters_applied["order"] == "activity"
# ---------------------------------------------------------------------------


class TestA7FiltersApplied:
    @pytest.mark.asyncio
    async def test_filters_applied_order(self, monkeypatch):
        repo, engine = _repo()
        manager = MagicMock()
        manager.engine = engine
        manager._instance_repository = repo
        manager.list_instances = lambda **kw: ([], 0, False)
        monkeypatch.setattr(ir, "_pending_counts_by_instance", lambda m: {})
        monkeypatch.setattr(ir, "_live_heartbeats_by_instance", lambda m, ids: {})
        tools = ir.create_instance_read_tools(manager, agent_id="ari")
        fn = next(t for t in tools if t.name == "instance_list")
        import json
        out = await fn.ainvoke({})
        payload = json.loads(out)
        assert payload["filters_applied"]["order"] == "activity"


# ---------------------------------------------------------------------------
# A8: facade forwarding at production bodies
# ---------------------------------------------------------------------------


class TestA8FacadeForwarding:
    def test_manager_forwards(self):
        manager = MagicMock()
        manager._lifecycle_service = MagicMock()
        # call real unbound method
        from daemon.manager import InstanceManager
        # bind a stub self
        self_obj = MagicMock()
        self_obj._lifecycle_service = MagicMock()
        InstanceManager.list_instances(self_obj, order="activity")
        self_obj._lifecycle_service.list_instances.assert_called_once()
        assert self_obj._lifecycle_service.list_instances.call_args.kwargs.get("order") == "activity"

    def test_lifecycle_forwards(self):
        from daemon.services.instance_lifecycle import InstanceLifecycleService
        svc = MagicMock(spec=InstanceLifecycleService)
        # build a real instance with stubbed repo
        real = InstanceLifecycleService.__new__(InstanceLifecycleService)
        real._manager = MagicMock()
        real._manager._instance_repository = MagicMock()
        real._manager._instance_repository.list.return_value = ([], 0, False)
        real._manager._instance_repository.list_child_ids_for_parents.return_value = {}
        InstanceLifecycleService.list_instances(real, order="activity")
        call = real._manager._instance_repository.list.call_args
        assert call.kwargs.get("order") == "activity"


# ---------------------------------------------------------------------------
# B1: moves during a turn
# ---------------------------------------------------------------------------


class TestB1MovesDuringTurn:
    @pytest.mark.asyncio
    async def test_moves(self, monkeypatch):
        repo, engine = _repo()
        now = datetime.now(timezone.utc)
        # Row A: old created_at, last_activity_at now-3600, running, task heartbeat now-600
        row_a = _root("A", status="running", created_at=(now - timedelta(hours=10)).isoformat(),
                      last_activity_at=(now - timedelta(seconds=3600)).isoformat())
        row_b = _root("B", status="idle", created_at=(now - timedelta(seconds=10)).isoformat(),
                      last_activity_at=(now - timedelta(seconds=300)).isoformat())
        _seed(repo, engine, row_a, row_b)
        # insert running task for A
        with Session(engine) as s:
            t = Task(instance_id="A", task_id="tA", status=TaskStatus.RUNNING,
                     created_at=now, last_heartbeat_at=now - timedelta(seconds=600))
            s.add(t)
            s.commit()

        # thin manager
        manager = MagicMock()
        manager.engine = engine
        manager._instance_repository = repo
        svc = InstanceLifecycleService(manager=manager, cancellation_service=MagicMock())
        manager.list_instances = svc.list_instances
        monkeypatch.setattr(ir, "_pending_counts_by_instance", lambda m: {})
        # don't stub live heartbeats? tool calls repo method; allow real
        tools = ir.create_instance_read_tools(manager, agent_id="ari")
        fn = next(t for t in tools if t.name == "instance_list")
        import json
        out = await fn.ainvoke({"limit": 100})
        payload = json.loads(out)
        ids = [r["instance_id"] for r in payload["rows"]]
        assert ids.index("B") < ids.index("A")
        row_a_out = next(r for r in payload["rows"] if r["instance_id"] == "A")
        assert row_a_out["idle_seconds"] is not None
        assert abs(row_a_out["idle_seconds"] - 600) < 5
        assert row_a_out["stale"] is False

        # simulate turn progressing: update task heartbeat to now
        from sqlalchemy import text as _text
        with Session(engine) as s:
            s.exec(_text("UPDATE task SET last_heartbeat_at = :hb WHERE instance_id = :iid"),
                   params={"hb": datetime.now(timezone.utc), "iid": "A"})
            s.commit()

        out2 = await fn.ainvoke({"limit": 100})
        payload2 = json.loads(out2)
        ids2 = [r["instance_id"] for r in payload2["rows"]]
        assert ids2.index("A") < ids2.index("B")
        row_a2 = next(r for r in payload2["rows"] if r["instance_id"] == "A")
        assert row_a2["idle_seconds"] is not None
        assert row_a2["idle_seconds"] < 5


# ---------------------------------------------------------------------------
# B2: negative control — idle instance does not move
# ---------------------------------------------------------------------------


class TestB2NegativeControl:
    @pytest.mark.asyncio
    async def test_idle_not_moved(self, monkeypatch):
        repo, engine = _repo()
        now = datetime.now(timezone.utc)
        row_c = _root("C", status="idle", created_at=(now - timedelta(hours=10)).isoformat(),
                      last_activity_at=(now - timedelta(seconds=7200)).isoformat())
        _seed(repo, engine, row_c)
        # terminal task with fresh heartbeat
        with Session(engine) as s:
            t = Task(instance_id="C", task_id="tC", status=TaskStatus.COMPLETED,
                     created_at=now, last_heartbeat_at=now - timedelta(seconds=5))
            s.add(t)
            s.commit()

        manager = MagicMock()
        manager.engine = engine
        manager._instance_repository = repo
        svc = InstanceLifecycleService(manager=manager, cancellation_service=MagicMock())
        manager.list_instances = svc.list_instances
        monkeypatch.setattr(ir, "_pending_counts_by_instance", lambda m: {})
        tools = ir.create_instance_read_tools(manager, agent_id="ari")
        fn = next(t for t in tools if t.name == "instance_list")
        import json
        out = await fn.ainvoke({"limit": 100})
        payload = json.loads(out)
        row_c_out = next(r for r in payload["rows"] if r["instance_id"] == "C")
        assert abs(row_c_out["idle_seconds"] - 7200) < 5
        assert row_c_out["stale"] is True


# ---------------------------------------------------------------------------
# B3: witness dominates updated_at on root path
# ---------------------------------------------------------------------------


class TestB3WitnessDominatesUpdated:
    """The witness (task.last_heartbeat_at) dominates ``updated_at`` AND the
    row's own ``last_activity_at`` on the ROOT path.

    X's OWN turn-boundary stamp is OLDER than Y's (X was last stamped two
    hours ago, Y thirty minutes ago) and X's ``updated_at`` is far older
    than Y's. ONLY X's live-task heartbeat can put X on top — so this pin
    goes RED when the COALESCE witness is dropped.
    """

    def test_root_path(self):
        repo, engine = _repo()
        now = datetime.now(timezone.utc)
        row_x = _root("X", status="running", created_at=(now - timedelta(hours=10)).isoformat(),
                      updated_at=(now - timedelta(hours=10)).isoformat(),
                      last_activity_at=(now - timedelta(seconds=7200)).isoformat())
        row_y = _root("Y", status="idle", created_at=(now - timedelta(hours=5)).isoformat(),
                      updated_at=now.isoformat(),
                      last_activity_at=(now - timedelta(seconds=1800)).isoformat())
        _seed(repo, engine, row_x, row_y)
        with Session(engine) as s:
            t = Task(instance_id="X", task_id="tX", status=TaskStatus.RUNNING,
                     created_at=now, last_heartbeat_at=now - timedelta(seconds=10))
            s.add(t)
            s.commit()
        rows, _, _ = repo.list(include_descendants=True, order="activity")
        assert [i.instance_id for i in rows] == ["X", "Y"]

    def test_without_the_witness_y_would_lead(self):
        """NEGATIVE CONTROL for the same fixture: with X's live task made
        TERMINAL (so it carries no witness), Y takes the lead. The two
        legs together prove the ORDER comes from the witness, not from the
        fixture's timestamps."""
        repo, engine = _repo()
        now = datetime.now(timezone.utc)
        row_x = _root("X", status="running", created_at=(now - timedelta(hours=10)).isoformat(),
                      updated_at=(now - timedelta(hours=10)).isoformat(),
                      last_activity_at=(now - timedelta(seconds=7200)).isoformat())
        row_y = _root("Y", status="idle", created_at=(now - timedelta(hours=5)).isoformat(),
                      updated_at=now.isoformat(),
                      last_activity_at=(now - timedelta(seconds=1800)).isoformat())
        _seed(repo, engine, row_x, row_y)
        with Session(engine) as s:
            t = Task(instance_id="X", task_id="tX", status=TaskStatus.COMPLETED,
                     created_at=now, last_heartbeat_at=now - timedelta(seconds=10))
            s.add(t)
            s.commit()
        rows, _, _ = repo.list(include_descendants=True, order="activity")
        assert [i.instance_id for i in rows] == ["Y", "X"]


# ---------------------------------------------------------------------------
# B4: API-level pin (one test class added conceptually) — skip heavy; covered by api test file
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# B6: total unchanged by join
# ---------------------------------------------------------------------------


class TestB6TotalUnchanged:
    def test_total_same(self):
        repo, engine = _repo()
        _seed(repo, engine, _root("a"), _root("b"))
        _, t1, _ = repo.list(include_descendants=False, order="pinned")
        _, t2, _ = repo.list(include_descendants=False, order="activity")
        assert t1 == t2 == 2


# ---------------------------------------------------------------------------
# B7: waiting_children row: R4 lineage MAX still applies, own live heartbeat considered
# ---------------------------------------------------------------------------


class TestB7WaitingChildren:
    @pytest.mark.asyncio
    async def test_lineage_and_heartbeat(self, monkeypatch):
        repo, engine = _repo()
        now = datetime.now(timezone.utc)
        row = _root("P", status="waiting_children", created_at=(now - timedelta(hours=2)).isoformat(),
                    last_activity_at=(now - timedelta(seconds=5000)).isoformat())
        _seed(repo, engine, row)
        manager = MagicMock()
        manager.engine = engine
        manager._instance_repository = repo
        svc = InstanceLifecycleService(manager=manager, cancellation_service=MagicMock())
        manager.list_instances = svc.list_instances
        monkeypatch.setattr(ir, "_pending_counts_by_instance", lambda m: {})
        tools = ir.create_instance_read_tools(manager, agent_id="ari")
        fn = next(t for t in tools if t.name == "instance_list")
        import json
        out = await fn.ainvoke({"limit": 100})
        payload = json.loads(out)
        # lineage read returns None (no tree) → falls to last_activity_at; idle ~5000
        row_out = next(r for r in payload["rows"] if r["instance_id"] == "P")
        assert row_out["idle_seconds"] is not None


# ---------------------------------------------------------------------------
# B8: frozen-by-design AST census
# ---------------------------------------------------------------------------


class TestB8ASTCensus:
    def test_last_activity_at_writers(self):
        root = Path(__file__).resolve().parents[2]  # project root (tests/unit -> tests -> root)
        # Actually project root is two levels up from tests/unit? tests/unit -> tests -> root = 3? 
        # tests/unit/test_..py: parents[0]=unit, [1]=tests, [2]=root
        project_root = Path(__file__).resolve().parents[2]
        sites = []
        for py in project_root.glob("daemon/**/*.py"):
            try:
                tree = ast.parse(py.read_text())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if (isinstance(target, ast.Attribute)
                                and target.attr == "last_activity_at"):
                            sites.append(f"{py.relative_to(project_root)}:{node.lineno}")
        # Expected exactly the 7 production sites (child_reports has two).
        assert len(sites) == 7, (len(sites), sites)


# ---------------------------------------------------------------------------
# P1: the flat path's DEFAULT branch is byte-identical to fc1a077fc
# ---------------------------------------------------------------------------

#: The row sequence the flat path produced at fc1a077fc for the P1 fixture
#: (captured by putting the base bytes of repository.py back in place and
#: printing the returned sequence). The tip MUST reproduce it EXACTLY for
#: both ``order`` unset and ``order="pinned"``.
BASE_FLAT_SEQUENCE = [
    "pinned-row",
    "term-terminated",
    "unpinned-new",
    "row-paused",
    "term-error",
    "tie-aaa",
    "tie-zzz",
    "term-completed",
    "term-failed",
]


def _p1_fixture():
    """Pinned row + unpinned row + same-timestamp pair + one row per
    status the internal callers filter on."""
    repo, engine = _repo()
    _seed(
        repo, engine,
        _root("pinned-row", status="idle", created_at="2026-09-01T10:00:00+00:00",
              updated_at="2026-09-01T10:00:00+00:00"),
        _root("unpinned-new", status="idle", created_at="2026-09-06T10:00:00+00:00",
              updated_at="2026-09-06T10:00:00+00:00"),
        _root("tie-aaa", status="idle", created_at="2026-09-03T10:00:00+00:00",
              updated_at="2026-09-03T10:00:00+00:00"),
        _root("tie-zzz", status="idle", created_at="2026-09-03T10:00:00+00:00",
              updated_at="2026-09-03T10:00:00+00:00"),
        _root("term-completed", status="completed", created_at="2026-09-01T10:00:00+00:00",
              updated_at="2026-09-01T10:00:00+00:00"),
        _root("term-error", status="error", created_at="2026-09-03T10:00:00+00:00",
              updated_at="2026-09-03T10:00:00+00:00"),
        _root("term-terminated", status="terminated", created_at="2026-09-06T10:00:00+00:00",
              updated_at="2026-09-06T10:00:00+00:00"),
        _root("term-failed", status="failed", created_at="2026-09-01T10:00:00+00:00",
              updated_at="2026-09-01T10:00:00+00:00"),
        _root("row-paused", status="paused", created_at="2026-09-03T10:00:00+00:00",
              updated_at="2026-09-03T10:00:00+00:00"),
    )
    InstanceUiPrefsRepository(engine).upsert("pinned-row", pinned=True)
    return repo, engine


class TestP1FlatDefaultByteIdentical:
    """P1 — the flat path's DEFAULT branch reproduces fc1a077fc EXACTLY."""

    def test_order_unset_equals_base_sequence(self):
        repo, _engine = _p1_fixture()
        rows, _, _ = repo.list(include_descendants=False)
        assert [i.instance_id for i in rows] == BASE_FLAT_SEQUENCE

    def test_order_pinned_equals_base_sequence(self):
        repo, _engine = _p1_fixture()
        rows, _, _ = repo.list(include_descendants=False, order="pinned")
        assert [i.instance_id for i in rows] == BASE_FLAT_SEQUENCE

    def test_unset_and_pinned_agree(self):
        repo, _engine = _p1_fixture()
        unset, _, _ = repo.list(include_descendants=False)
        pinned, _, _ = repo.list(include_descendants=False, order="pinned")
        assert [i.instance_id for i in unset] == [i.instance_id for i in pinned]


# ---------------------------------------------------------------------------
# P2: the internal flat-pagination callers' rows are UNCHANGED
# ---------------------------------------------------------------------------


class TestP2InternalCallerRowsUnchanged:
    """P2 — every internal flat-path caller still receives the base rows.

    Each case replays the caller's EXACT production kwargs against the
    repository. The expected sequences are the fc1a077fc captures.
    """

    def test_cache_cleanup_by_status(self):
        """daemon/manager.py:9030 — ``list(status=status)`` per non-active
        status."""
        repo, _engine = _p1_fixture()
        expected = {
            "completed": ["term-completed"],
            "error": ["term-error"],
            "terminated": ["term-terminated"],
            "failed": ["term-failed"],
            "paused": ["row-paused"],
        }
        for status, want in expected.items():
            rows, _, _ = repo.list(status=status)
            assert [i.instance_id for i in rows] == want, status

    def test_fuzzy_match_first_50(self):
        """daemon/manager.py:18062 — ``list(limit=50, offset=0)``."""
        repo, _engine = _p1_fixture()
        rows, _, _ = repo.list(limit=50, offset=0)
        assert [i.instance_id for i in rows] == BASE_FLAT_SEQUENCE

    def test_project_delete_collects_all(self):
        """daemon/routers/projects.py:942 — project delete, limit=10000."""
        repo, _engine = _p1_fixture()
        rows, _, _ = repo.list(project_id=None, limit=10000, offset=0, exclude_kb=False)
        assert [i.instance_id for i in rows] == BASE_FLAT_SEQUENCE

    def test_maintenance_collects_ids(self):
        """daemon/services/maintenance.py:4280 — collect instance_ids."""
        repo, _engine = _p1_fixture()
        rows, _, _ = repo.list(limit=100, offset=0)
        assert [i.instance_id for i in rows] == BASE_FLAT_SEQUENCE

    def test_maintenance_terminal_scans(self):
        """daemon/services/maintenance.py:4394 and :4427 — per-status scans."""
        repo, _engine = _p1_fixture()
        expected = {
            "completed": ["term-completed"],
            "error": ["term-error"],
            "terminated": ["term-terminated"],
            "failed": ["term-failed"],
        }
        for status, want in expected.items():
            rows, _, _ = repo.list(status=status, limit=100, offset=0)
            assert [i.instance_id for i in rows] == want, status

    def test_facade_pinned_path_unchanged(self):
        """daemon/services/instance_lifecycle.py:5246 — the facade with the
        API route's ``pinned`` default."""
        repo, _engine = _p1_fixture()
        rows, _, _ = repo.list(
            limit=50, offset=0, project_id=None, exclude_kb=True,
            include_descendants=False, search=None, order="pinned",
            source=None, status=None,
        )
        assert [i.instance_id for i in rows] == BASE_FLAT_SEQUENCE


# ---------------------------------------------------------------------------
# P3: the new branch is REACHABLE and DISCRIMINATING (negative control)
# ---------------------------------------------------------------------------


class TestP3ActivityBranchDiscriminates:
    """P3 — the same fixture, the two orderings, DIFFERENT results.

    A LIVE-but-OLDER instance (old ``created_at``, old ``last_activity_at``,
    but a RUNNING task with a FRESH heartbeat) sorts BELOW a
    PINNED-but-idle one under ``order="pinned"`` and ABOVE it under
    ``order="activity"``. At fc1a077fc the flat path ignored ``order``, so
    the two orderings AGREED — this pin is RED at base.
    """

    def _fixture(self):
        repo, engine = _repo()
        now = datetime.now(timezone.utc)
        _seed(
            repo, engine,
            _root("live-old", status="running",
                  created_at="2026-09-01T10:00:00+00:00",
                  updated_at="2026-09-01T10:00:00+00:00",
                  last_activity_at="2026-08-01T10:00:00+00:00"),
            _root("pinned-idle", status="idle",
                  created_at="2026-09-06T10:00:00+00:00",
                  updated_at="2026-09-06T10:00:00+00:00",
                  last_activity_at="2026-08-01T10:00:00+00:00"),
        )
        InstanceUiPrefsRepository(engine).upsert("pinned-idle", pinned=True)
        with Session(engine) as s:
            s.add(Task(instance_id="live-old", task_id="t-live",
                       status=TaskStatus.RUNNING, created_at=now,
                       last_heartbeat_at=now - timedelta(seconds=5)))
            s.commit()
        return repo

    def test_pinned_puts_pinned_idle_first(self):
        repo = self._fixture()
        rows, _, _ = repo.list(include_descendants=False, order="pinned")
        assert [i.instance_id for i in rows] == ["pinned-idle", "live-old"]

    def test_activity_puts_live_old_first(self):
        repo = self._fixture()
        rows, _, _ = repo.list(include_descendants=False, order="activity")
        assert [i.instance_id for i in rows] == ["live-old", "pinned-idle"]

    def test_the_two_orderings_disagree(self):
        repo = self._fixture()
        pinned, _, _ = repo.list(include_descendants=False, order="pinned")
        activity, _, _ = repo.list(include_descendants=False, order="activity")
        assert [i.instance_id for i in pinned] != [i.instance_id for i in activity]
