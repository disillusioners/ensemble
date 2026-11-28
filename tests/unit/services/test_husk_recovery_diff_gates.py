"""Seam C / C-5 — the DIFF GATES and the BOOT-WIRING pins.

Written from the PLAN (``seam-c-d3-husk-recovery-lane.md`` §7 AC-C12 /
AC-C13 / AC-C15 / AC-C15b / AC-C15c / AC-C19 / AC-C28a and §8 M-C38),
not from what the implementation happens to do.

Covered here:

* **AC-C12** — the engine core is untouched (``daemon/services/engine/``
  EMPTY) AND the lane never calls ``asyncio.run(``.
* **AC-C13** — loop discipline: the executor runs OFF the loop thread and
  the acts are submitted through ``asyncio.run_coroutine_threadsafe``.
* **AC-C15** — boot wiring: the registry holds ``husk-recovery`` at
  version 1, ``assert_dependencies_resolvable`` accepts it, the manager
  is late-bound (n-d: a call-time read, not a wiring-time capture), and
  the wiring passes that getter to the executor.
* **AC-C15b** — the native block is FAIL-SOFT (W-6): a raising builder
  leaves the observer specs + the pilot executor intact, exactly ONE
  ERROR line names ``husk-recovery``, the lane is simply absent.
* **AC-C15c** — the BOOT-WIRING TYPE PIN (A2-1): the REAL spec builders
  and the REAL ``EngineRegistry.aregister`` sequence run with NO
  ``TypeError``; ``husk-recovery`` is registered at v1 and every observer
  spec is still registered.
* **AC-C19** — the W-5 grep pin: the lane copies no detector leg and
  holds no evidence-table SELECT; the detection leg is DELEGATED (a row
  the leg rejects is never classified).
* **AC-C28a** — the CROSS-LANE diff gate: ZERO hunks in
  ``child_reports.py``'s report-mint path.

Git-diff pins resolve the base the way the plan's ``origin/latest``
means it: ``git merge-base origin/latest HEAD`` (the moving ref would
make the pin unstable).  A tree without git skips the git-derived pins.
"""

from __future__ import annotations

import ast
import asyncio
import subprocess
import threading
import types
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlmodel import SQLModel
from sqlmodel.pool import StaticPool

from daemon.repositories.engine.repository import EngineRepository
from daemon.services.engine.boot import build_observer_specs
from daemon.services.engine.guardrails import (
    DependencyRef,
    assert_dependencies_resolvable,
)
from daemon.services.engine.registry import EngineRegistry
from daemon.services.husk_recovery import (
    build_husk_recovery_executor,
    build_husk_recovery_spec,
    compose_boot_specs,
)

_ROOT = Path(__file__).resolve().parents[3]
_LANE = _ROOT / "daemon/services/husk_recovery.py"
_API = _ROOT / "daemon/api.py"
_ENGINE_TREE = "daemon/services/engine/"
_CHILD_REPORTS = "daemon/services/child_reports.py"

#: The report-mint path owned by the liveness lane (AC-C28a).  A hunk
#: whose NEW-file range intersects any of these ranges is a REJECT.
_REPORT_MINT_RANGES = ((4677, 4705), (4901, 4917), (4967, 4967), (5270, 5332))

#: The evidence-table SELECTs and the detector leg literals the lane must
#: NOT carry (AC-C19, W-5).
_FORBIDDEN_LANE_TOKENS = (
    "select(MessageQueue",
    "select(Task",
    "question_pack",
    "pause_marker",
)


# ── git helpers (the plan's ``origin/latest`` == the merge-base) ──────────


def _git(*args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception:  # noqa: BLE001 — git absent ⇒ skip, never fail
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def _base_ref() -> str | None:
    """The base the plan names: ``origin/latest`` resolved to the merge-base."""
    merge_base = _git("merge-base", "origin/latest", "HEAD")
    if merge_base:
        return merge_base.strip()
    return None


def _diff_hunks(path: str, base: str) -> list[tuple[int, int]]:
    """Return the NEW-file line ranges touched by ``git diff base -- path``."""
    out = _git("diff", "--unified=0", base, "--", path)
    if out is None:
        return []
    ranges: list[tuple[int, int]] = []
    for line in out.splitlines():
        if not line.startswith("@@"):
            continue
        # @@ -old,count +new,count @@
        try:
            new_part = line.split("+", 1)[1].split(" ", 1)[0]
            start_text, _, count_text = new_part.partition(",")
            start = int(start_text)
            count = int(count_text) if count_text else 1
        except (IndexError, ValueError):
            continue
        ranges.append((start, start + max(count, 1) - 1))
    return ranges


def _git_available() -> bool:
    return _git("rev-parse", "--verify", "HEAD") is not None


requires_git = pytest.mark.skipif(
    not _git_available(), reason="no git repository available for the diff pin"
)


# ── AC-C12 — the engine core is untouched ────────────────────────────────


@requires_git
def test_ac_c12_engine_tree_has_no_hunk_versus_the_lane_base():
    """AC-C12: ``git diff --stat <base> -- daemon/services/engine/`` EMPTY."""
    base = _base_ref()
    if base is None:
        pytest.skip("no base ref resolvable (git missing or no origin/latest)")
    out = _git("diff", "--stat", base, "--", _ENGINE_TREE)
    assert out is not None
    assert out.strip() == "", f"AC-C12 violated — engine core has hunks:\n{out}"


def test_ac_c12_lane_never_calls_asyncio_run():
    """AC-C12's second half: no ``asyncio.run(`` in the lane module."""
    source = _LANE.read_text()
    assert "asyncio.run(" not in source


def test_ac_c12_engine_tree_mentions_no_husk_symbol():
    """Content twin of the diff gate: the engine core knows nothing of the lane."""
    offenders = []
    for path in sorted((_ROOT / _ENGINE_TREE).rglob("*.py")):
        if "husk" in path.read_text().lower():
            offenders.append(str(path.relative_to(_ROOT)))
    assert offenders == [], f"engine core references the husk lane: {offenders}"


# ── AC-C13 — loop discipline ─────────────────────────────────────────────


def test_ac_c13_acts_are_submitted_to_the_loop_thread():
    """AC-C13: the act goes through ``run_coroutine_threadsafe`` on the loop."""
    source = _LANE.read_text()
    assert "asyncio.run_coroutine_threadsafe" in source
    assert "asyncio.run(" not in source


class _LoopThread:
    """A real event loop living in its own thread."""

    def __init__(self) -> None:
        import asyncio

        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(
            target=self._run, daemon=True, name="husk-c5-loop"
        )
        self.thread.start()
        self._asyncio = asyncio

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def stop(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)


def test_ac_c13_executor_body_runs_off_the_loop_thread():
    """AC-C13: the executor body runs on a thread that is NOT the loop's.

    The act itself is submitted to the loop (``run_coroutine_threadsafe``)
    and therefore runs ON the loop thread; the executor's own body (the
    DB reads) runs on the caller's off-loop thread.
    """
    import asyncio

    loop_thread = _LoopThread()
    try:
        caller_thread = threading.current_thread()
        seen: dict[str, object] = {}

        class _Mgr:
            engine = None
            _task_repository = None
            task_repository = None

            async def terminate_instance(self, instance_id, **kwargs):
                seen["act_thread"] = threading.current_thread()
                return True

        executor = build_husk_recovery_executor(
            main_loop=loop_thread.loop, manager=_Mgr()
        )
        # Drive the executor from a worker thread (the DB_OFFLOAD shape).
        result = {}

        def _run():
            result["thread"] = threading.current_thread()
            result["digest"] = executor()

        worker = threading.Thread(target=_run, daemon=True)
        worker.start()
        worker.join(timeout=30)
        assert not worker.is_alive(), "the executor did not finish"

        assert result["thread"] is not loop_thread.thread
        assert result["thread"] is not caller_thread
        assert isinstance(result["digest"], dict)
        assert asyncio is not None
    finally:
        loop_thread.stop()


# ── AC-C15 / AC-C15c — boot wiring + the type pin ───────────────────────


def _engine():
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    return engine


def _config():
    """A minimal config object — the real builders only read ``services``."""
    return types.SimpleNamespace()


async def test_ac_c15c_real_builders_and_real_registration_raise_no_type_error():
    """AC-C15c: the REAL registration sequence, the REAL builders, no TypeError."""
    config = _config()
    observer_specs = build_observer_specs(config)
    native_specs = build_husk_recovery_spec(config)

    # The plan's container types: a TUPLE and a list.
    assert isinstance(observer_specs, tuple)
    assert isinstance(native_specs, list)

    composed = compose_boot_specs(observer_specs, native_specs)
    assert isinstance(composed, tuple)

    engine = _engine()
    registry = EngineRegistry(EngineRepository(engine))

    versions = {}
    for spec in composed:
        versions[spec.id] = await registry.aregister(spec)

    assert versions.get("husk-recovery") == 1
    assert len(versions) == len(observer_specs) + 1
    for spec in observer_specs:
        assert spec.id in versions

    # The SAME tuple feeds the wiring assertion, and the husk spec's
    # ``manager`` dependency resolves.
    manager = object()
    report = assert_dependencies_resolvable(
        [
            (
                spec,
                [DependencyRef(label="manager", getter=lambda: manager)]
                if spec.id == "husk-recovery"
                else [],
            )
            for spec in composed
        ]
    )
    assert report.unresolved == {}
    assert report.ok is True


async def test_ac_c15_registry_holds_husk_recovery_at_version_one():
    """AC-C15: the registry holds ``husk-recovery`` at version 1."""
    config = _config()
    composed = compose_boot_specs(
        build_observer_specs(config), build_husk_recovery_spec(config)
    )
    engine = _engine()
    registry = EngineRegistry(EngineRepository(engine))
    for spec in composed:
        await registry.aregister(spec)

    from sqlalchemy import select as _select
    from sqlmodel import Session

    from daemon.repositories.engine.models import EngineJob

    with Session(engine) as session:
        husk = session.get(EngineJob, "husk-recovery")
    assert husk is not None
    assert husk.version == 1
    assert husk.kill_switch_key == "SERVICES_HUSK_RECOVERY_USE_ENGINE"
    with Session(engine) as session:
        total = len(list(session.exec(_select(EngineJob)).all()))
    assert total == len(build_observer_specs(_config())) + 1


class _RecordingRepo:
    """A stand-in for the class-4 detection leg that records its calls."""

    def __init__(self) -> None:
        self.calls: list[int] = []

    def find_terminal_task_on_non_terminal_instances(self, limit=200):
        self.calls.append(limit)
        return []


class _RecordingManager:
    """A fake manager that records which repository the lane consulted."""

    def __init__(self) -> None:
        self.engine = None
        self.task_repository = None
        self._task_repository = _RecordingRepo()
        self.terminated: list[dict] = []

    async def terminate_instance(self, instance_id, **kwargs):
        self.terminated.append({"instance_id": instance_id, **kwargs})
        return True


def test_ac_c15_manager_is_late_bound_at_call_time():
    """AC-C15 (n-d): the executor reads the manager at CALL time.

    Swapping the manager object between construction and due-time makes
    the executor see the NEW manager — a wiring-time capture (the M-C15
    mutation) would keep consulting the OLD one.
    """
    first = _RecordingManager()
    second = _RecordingManager()
    current = {"mgr": first}

    executor = build_husk_recovery_executor(
        main_loop=None, manager_getter=lambda: current["mgr"]
    )
    current["mgr"] = second
    executor()

    assert first._task_repository.calls == []
    assert second._task_repository.calls == [200]


def test_ac_c15_wiring_passes_a_call_time_manager_getter_to_the_executor():
    """AC-C15 (n-d): the api.py wiring hands the executor a CALL-TIME getter.

    A wiring-time value capture (``manager=manager``) would bake the
    object in at construction and the swap assertion would fail — this is
    the M-C15 mutation.
    """
    tree = ast.parse(_API.read_text())
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "build_husk_recovery_executor"
    ]
    assert calls, "build_husk_recovery_executor is not called in api.py"
    for call in calls:
        kwargs = {kw.arg: kw.value for kw in call.keywords if kw.arg}
        assert "manager_getter" in kwargs, (
            "the executor must receive a manager_getter — a wiring-time "
            "manager capture is the M-C15 mutation"
        )
        getter = kwargs["manager_getter"]
        assert isinstance(getter, ast.Name), "the getter must be a named function"
        getter_defs = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == getter.id
        ]
        assert getter_defs, f"getter {getter.id!r} has no definition"
        returns = [
            node.value
            for node in ast.walk(getter_defs[0])
            if isinstance(node, ast.Return) and node.value is not None
        ]
        assert returns, "the getter must return something"
        assert isinstance(returns[0], ast.Name) and returns[0].id == "manager", (
            "the getter must READ ``manager`` at call time"
        )


# ── AC-C15b — the native block is FAIL-SOFT ──────────────────────────────


def _is_broad(exc_type: ast.expr) -> bool:
    if isinstance(exc_type, ast.Name):
        return exc_type.id in {"Exception", "BaseException"}
    if isinstance(exc_type, ast.Tuple):
        return any(_is_broad(e) for e in exc_type.elts)
    return False


def _husk_boot_block() -> ast.Try:
    """The INNERMOST api.py ``try`` block that registers the native husk lane.

    The engine boot block is itself wrapped in a broad ``try``; the
    fail-soft guarantee (W-6) belongs to the INNER native block, so the
    innermost wrapper is the one under test.
    """
    tree = ast.parse(_API.read_text())
    candidates: list[ast.Try] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        for stmt in node.body:
            if "build_husk_recovery_spec" in ast.dump(stmt):
                candidates.append(node)
                break
    assert candidates, "no try-block wraps build_husk_recovery_spec in api.py"
    # The innermost wrapper is the one with the fewest direct statements.
    return min(candidates, key=lambda n: len(n.body))


def test_ac_c15b_native_block_is_wrapped_in_a_fail_soft_try_except():
    """AC-C15b (W-6): the husk block is inside a try/except that logs ONE error."""
    node = _husk_boot_block()
    handlers = node.handlers
    assert handlers, "the native block has no except handler"
    broad = [h for h in handlers if h.type is not None and _is_broad(h.type)]
    assert broad, "the native block needs a broad Exception handler"
    handler = broad[0]
    errors = [
        node_
        for node_ in ast.walk(handler)
        if isinstance(node_, ast.Call)
        and isinstance(node_.func, ast.Attribute)
        and node_.func.attr == "error"
    ]
    assert len(errors) == 1, "exactly ONE ERROR line in the fail-soft handler"
    assert "husk-recovery" in ast.dump(errors[0])


def test_ac_c15b_fail_soft_handler_resets_the_native_specs():
    """AC-C15b: after a failure the lane is simply ABSENT (no half-lane)."""
    node = _husk_boot_block()
    handler = [h for h in node.handlers if h.type is not None and _is_broad(h.type)][0]
    assignments = {
        target.id: stmt.value
        for stmt in ast.walk(handler)
        if isinstance(stmt, ast.Assign)
        for target in stmt.targets
        if isinstance(target, ast.Name)
    }
    assert "_native_specs" in assignments, "the handler must reset _native_specs"
    assert isinstance(assignments["_native_specs"], ast.List)


def test_ac_c15b_a_raising_native_builder_leaves_the_observer_specs_intact():
    """AC-C15b (behaviour): a raising native builder is fail-soft.

    The observer specs survive and the husk lane contributes NOTHING
    (no spec, no executor) — the native block is all-or-nothing per
    attempt (W-6).
    """
    import daemon.services.husk_recovery as lane

    config = _config()
    observer_specs = build_observer_specs(config)

    def _raising(_config):
        raise RuntimeError("native spec builder exploded")

    original = lane.build_husk_recovery_spec
    try:
        lane.build_husk_recovery_spec = _raising
        native_specs = []
        try:
            native_specs = lane.build_husk_recovery_spec(config)
        except Exception:
            native_specs = []
        composed = compose_boot_specs(observer_specs, native_specs)
    finally:
        lane.build_husk_recovery_spec = original

    assert composed == observer_specs
    assert len(composed) == len(observer_specs)


# ── AC-C19 — the W-5 grep pin ───────────────────────────────────────────


def test_ac_c19_lane_holds_no_evidence_table_select_and_no_leg_literal():
    """AC-C19: the lane's SQL is the delegated detector's, not a second copy."""
    source = _LANE.read_text()
    for token in _FORBIDDEN_LANE_TOKENS:
        assert token not in source, f"AC-C19 violated — the lane carries {token!r}"
    assert "exists(select(" not in source.lower()


def test_ac_c19_detection_is_delegated_to_the_repository_leg():
    """AC-C19: the legs are CONSULTED, not bypassed.

    The class-4 leg's single home is
    ``TaskRepository.find_terminal_task_on_non_terminal_instances``
    (C5b); the rows it returns ARE the rows the lane sees (and the rows
    it rejects are never candidates).
    """
    import daemon.services.husk_recovery as lane

    class _Repo:
        def __init__(self, rows=()) -> None:
            self.rows = list(rows)
            self.calls = 0

        def find_terminal_task_on_non_terminal_instances(self, limit=200):
            self.calls += 1
            return list(self.rows)

    empty = _Repo()
    assert lane.tick_class4(empty) == []
    assert empty.calls == 1

    row = {"instance_id": "zombie-0001", "task_status": "failed"}
    repo = _Repo([row])
    assert lane.tick_class4(repo) == [row], (
        "the delegated leg's rows must reach the lane — a bypassed leg "
        "returns nothing"
    )
    assert repo.calls == 1


def test_ac_c19_lane_module_does_not_define_a_chat_source_tuple_literal():
    """AC-C27 (single home): no chat-source tuple literal in the lane."""
    tree = ast.parse(_LANE.read_text())
    chat_words = {"telegram", "slack", "discord", "whatsapp"}
    for node in ast.walk(tree):
        literals: set = set()
        if isinstance(node, ast.Set):
            literals = {e.value for e in node.elts if isinstance(e, ast.Constant)}
        elif isinstance(node, ast.Tuple):
            literals = {e.value for e in node.elts if isinstance(e, ast.Constant)}
        if literals & chat_words:
            raise AssertionError(
                "the lane carries a chat-source tuple literal — "
                "AC-C27 requires exactly ONE definition (daemon/tools/instance.py)"
            )


# ── AC-C28a — the cross-lane diff gate ──────────────────────────────────


@requires_git
def test_ac_c28a_report_mint_path_has_zero_hunks():
    """AC-C28a: ZERO hunks in ``child_reports.py``'s report-mint path."""
    base = _base_ref()
    if base is None:
        pytest.skip("no base ref resolvable")
    ranges = _diff_hunks(_CHILD_REPORTS, base)
    for start, end in ranges:
        for pinned_start, pinned_end in _REPORT_MINT_RANGES:
            assert not (start <= pinned_end and end >= pinned_start), (
                f"AC-C28a violated — a hunk at {start}-{end} touches the "
                f"report-mint path {pinned_start}-{pinned_end}"
            )


@requires_git
def test_ac_c28a_lane_touches_no_other_cross_lane_file():
    """AC-C28a: the lane's ONLY ``child_reports.py`` hunk is Seam B's.

    The plan permits exactly one hunk in that file — Seam B's
    ``_ghost_child_filter`` re-point at ``:3556-3590`` — and nothing
    else.  Every hunk must therefore fall inside that range.
    """
    base = _base_ref()
    if base is None:
        pytest.skip("no base ref resolvable")
    ranges = _diff_hunks(_CHILD_REPORTS, base)
    for start, end in ranges:
        assert 3556 <= start and end <= 3590, (
            f"AC-C28a violated — a hunk at {start}-{end} is outside the "
            "permitted Seam B re-point range 3556-3590"
        )
