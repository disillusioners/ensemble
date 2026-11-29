"""Liveness truth classifier pins — P1-9a + P1-rider (57 pins: LTC-01..29, PIN-1..6,
fleet/sink/C1/C2/O1/F4 local coverage, rider B1–B3, A1–A4, C-def, paused ruling).

Three legs per pin: head-GREEN (this file at the lane head), base-RED (this file
copied onto base 3b71dd0c3 — the new modules are absent there, so the RED is an
IMPORT FAILURE and is honestly a WEAK red), and a targeted mutation leg at head
that flips the discriminating behaviour.  The load-bearing bidirectional
evidence lives on the P2/P3 consumers.

Determinism: ``now`` is injected and rows are backdated; no sleeps, no network,
no live DB.  Hermetic fakes everywhere except LTC-06, which uses a real
``TaskRepository`` over in-memory SQLite StaticPool to prove the BOUND I4(b)
source (``get_by_instance``, ``created_at DESC`` / ``id DESC`` tie-break).
"""

from __future__ import annotations

import ast
from dataclasses import fields
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

# ─────────────────────────────────────────────────────────────────────────────
# COLLECTION-TIME IMPORT PROVENANCE — MUST run BEFORE ANY daemon.services.* import
# (plan-overview §10, POK verify-baseleg-01 / -02).  A wrong-tree import fails
# collection here, distinct from the genuine base-RED import failure below.
# ─────────────────────────────────────────────────────────────────────────────
_REPO_ROOT = Path(__file__).resolve().parents[3]  # tests/unit/services/<file>.py -> repo root
import daemon.services.child_reports as _cr  # noqa: E402 - provenance anchor exists at base AND head

assert Path(_cr.__file__).resolve().is_relative_to(_REPO_ROOT), (
    f"wrong-tree import: {_cr.__file__} is not under {_REPO_ROOT}"
)
print(f"IMPORT_PROVENANCE child_reports={_cr.__file__} repo_root={_REPO_ROOT}")

# Guarded so the LTC-22 CONTROL row can still run at base (where the two new
# modules do not exist).  Every other pin calls _head() and REDs there.
try:
    from daemon import liveness_vocabulary as _vocab  # noqa: E402
    from daemon.services import liveness_truth as _lt  # noqa: E402

    print(f"IMPORT_PROVENANCE liveness_vocabulary={_vocab.__file__}")
    print(f"IMPORT_PROVENANCE liveness_truth={_lt.__file__}")
    _HEAD_IMPORT_ERROR: str | None = None
except Exception as _exc:  # noqa: BLE001 - base leg: the weak RED
    _HEAD_IMPORT_ERROR = repr(_exc)
    _vocab = None  # type: ignore[assignment]
    _lt = None  # type: ignore[assignment]
    print(f"IMPORT_PROVENANCE liveness_truth=UNAVAILABLE ({_HEAD_IMPORT_ERROR})")


def _head() -> tuple[Any, Any]:
    """Fail a pin at base without failing collection (keeps LTC-22 GREEN)."""
    assert _HEAD_IMPORT_ERROR is None, f"HEAD module import failed: {_HEAD_IMPORT_ERROR}"
    assert _lt is not None and _vocab is not None
    return _lt, _vocab


# ─────────────────────────────────────────────────────────────────────────────
# Hermetic fixture helpers (no clock, no network, no live DB)
# ─────────────────────────────────────────────────────────────────────────────

FIXED_NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def _boom(*_args: Any, **_kwargs: Any) -> Any:
    raise RuntimeError("probe fault")


class _Row:
    """An ORM-shaped instance row — deliberately NO __getitem__ (LTC-25)."""

    def __init__(
        self,
        instance_id: str = "i-1",
        status: str = "running",
        parent_id: str | None = None,
        source_type: str | Any = "telegram",
        version: int = 1,
    ) -> None:
        self.instance_id = instance_id
        self.status = status
        self.parent_id = parent_id
        self.instance_metadata = {"source_type": source_type}
        self.version = version


class _TaskRow:
    """A Task-shaped row for the I4(b) tie-break (status/created_at/id)."""

    def __init__(self, row_id: int, status: str, created_at: datetime) -> None:
        self.id = row_id
        self.status = status
        self.created_at = created_at
        self.last_heartbeat_at = created_at


class _FakeInstanceRepo:
    def __init__(
        self,
        row: _Row | None = None,
        never: tuple[str, ...] = (),
        tree: tuple[str, ...] = (),
        *,
        raise_get: bool = False,
        raise_never: bool = False,
        raise_tree: bool = False,
    ) -> None:
        self.row = row if row is not None else _Row()
        self.never = set(never)
        self.tree = list(tree)
        self.raise_get = raise_get
        self.raise_never = raise_never
        self.raise_tree = raise_tree
        self.never_calls: list[list[str]] = []

    def get(self, instance_id: str) -> _Row:
        if self.raise_get:
            _boom()
        return self.row

    def filter_never_dispatched_ids(self, instance_ids: list[str]) -> set[str]:
        self.never_calls.append(list(instance_ids))
        if self.raise_never:
            _boom()
        return self.never & set(instance_ids)

    def get_tree_ids_permanent(self, instance_id: str) -> list[str]:
        if self.raise_tree:
            _boom()
        return list(self.tree)

    def find_non_terminal_instance_ids(self) -> list[str]:
        return [self.row.instance_id]

    def get_statuses(self, ids: list[str]) -> dict[str, str]:
        return {i: self.row.status for i in ids}


class _FakeTaskRepo:
    def __init__(
        self,
        tasks: tuple[_TaskRow, ...] = (),
        live: tuple[Any, ...] = (),
        heartbeat: bool = False,
        freshest: str | None = "2026-11-28T11:00:00+00:00",
        *,
        raise_terminal: bool = False,
        raise_heartbeat: bool = False,
        raise_freshest: bool = False,
    ) -> None:
        self.tasks = list(tasks)
        self.live = list(live)
        self.heartbeat = heartbeat
        self.freshest = freshest
        self.raise_terminal = raise_terminal
        self.raise_heartbeat = raise_heartbeat
        self.raise_freshest = raise_freshest

    def get_by_instance(self, instance_id: str) -> list[_TaskRow]:
        if self.raise_terminal:
            _boom()
        return list(self.tasks)

    def list_live_delivery_tasks_for_instance(self, instance_id: str) -> list[Any]:
        return list(self.live)

    def child_has_recent_live_heartbeat(self, instance_id: str, threshold: int) -> bool:
        if self.raise_heartbeat:
            _boom()
        return self.heartbeat

    def freshest_witness_at(self, instance_id: str) -> str | None:
        if self.raise_freshest:
            _boom()
        return self.freshest


def _terminal_task(status: str = "completed", row_id: int = 1) -> _TaskRow:
    return _TaskRow(row_id, status, FIXED_NOW - timedelta(hours=1))


def _classify(**kw: Any) -> Any:
    """Build a deterministic fixture and run the classifier once."""
    lt, _ = _head()
    row = kw.pop("row", _Row())
    tasks = kw.pop("tasks", ())
    live = kw.pop("live", ())
    heartbeat = kw.pop("heartbeat", False)
    freshest = kw.pop("freshest", "2026-11-28T11:00:00+00:00")
    graph = kw.pop("graph", False)
    mission = kw.pop("mission", False)
    bus = kw.pop("bus", 0)
    report = kw.pop("report", False)
    final = kw.pop("final", False)
    root = kw.pop("root", None)
    instance_repo = kw.pop("instance_repo", None) or _FakeInstanceRepo(row=row)
    task_repo = kw.pop("task_repo", None) or _FakeTaskRepo(
        tasks=tasks, heartbeat=heartbeat, freshest=freshest,
    )

    probes: dict[str, Any] = {
        "instance_id": kw.pop("instance_id", row.instance_id),
        "instance_repository": instance_repo,
        "task_repository": task_repo,
        "graph_task_probe": (lambda _i: graph) if not kw.pop("raise_graph", False) else _boom,
        "live_delivery_probe": (lambda _i: list(live)) if not kw.pop("raise_delivery", False) else _boom,
        "mission_obligation_reader": (lambda _i: mission) if not kw.pop("raise_mission", False) else _boom,
        "report_obligation_probe": (lambda _i: report) if not kw.pop("raise_report", False) else _boom,
        "bus_pending_probe": (lambda _i: bus) if not kw.pop("raise_bus", False) else _boom,
        "final_report_probe": (lambda _p, _c: final) if not kw.pop("raise_final", False) else _boom,
        "user_facing_root_probe": root,
        "now": kw.pop("now", FIXED_NOW),
    }
    probes.update(kw)  # explicit probe overrides win
    return lt.classify_instance_liveness(**probes)


def _verdict_tuple(v: Any) -> tuple[Any, ...]:
    """eq=False verdicts: compare their frozen field values explicitly."""
    return tuple(getattr(v, f.name) for f in fields(v))


# ─────────────────────────────────────────────────────────────────────────────
# Static import-graph helpers (LTC-01 / PIN-1)
# ─────────────────────────────────────────────────────────────────────────────

def _own_imports(module_path: Path) -> list[str]:
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
        elif isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
    return names


# ─────────────────────────────────────────────────────────────────────────────
# LTC-01 .. LTC-29
# ─────────────────────────────────────────────────────────────────────────────

def test_ltc_01_classifier_import_graph_is_cycle_free() -> None:
    """LTC-01: static AST over the classifier's OWN imports — no repositories/services import.

    Not a transitive sys.modules check: daemon/services/__init__.py eagerly
    imports sibling services, so a transitive check would be unsatisfiable.
    """
    lt, _ = _head()
    imports = _own_imports(Path(lt.__file__).resolve())
    assert not [n for n in imports if n.startswith("daemon.repositories") or n.startswith("daemon.services")]
    assert "daemon.constants" in imports  # P1-3's canonical terminal set lives in this module


def test_ltc_02_liveness_class_values_is_the_frozen_7_tuple() -> None:
    """LTC-02: LIVENESS_CLASS_VALUES is exactly the frozen 7-tuple, in order."""
    _, vocab = _head()
    assert vocab.LIVENESS_CLASS_VALUES == (
        "alive_executing", "waiting_legitimate", "paused", "never_dispatched",
        "status_claim_refuted", "delivery_carrier_absent", "unknown",
    )


def test_ltc_03_verdict_has_exactly_the_7_frozen_fields() -> None:
    """LTC-03: LivenessVerdict has exactly 7 fields in the frozen order."""
    _, vocab = _head()
    assert [f.name for f in fields(vocab.LivenessVerdict)] == [
        "instance_id", "klass", "flavor", "policy_exempt", "reasons", "witnesses", "unknown_reason",
    ]


def test_ltc_04_truth_table_reaches_every_class() -> None:
    """LTC-04: one deterministic fixture per class reaches all seven."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    cases = {
        K.ALIVE_EXECUTING: _classify(graph=True),
        K.WAITING_LEGITIMATE: _classify(
            row=_Row(status="waiting_children", parent_id="p"),
            instance_repo=_FakeInstanceRepo(
                row=_Row(status="waiting_children", parent_id="p"), tree=("child-1",)
            ),
            mission=True,
        ),
        K.PAUSED: _classify(row=_Row(status="paused")),
        K.NEVER_DISPATCHED: _classify(instance_repo=_FakeInstanceRepo(never=("i-1",))),
        K.STATUS_CLAIM_REFUTED: _classify(tasks=(_terminal_task("completed"),)),
        K.DELIVERY_CARRIER_ABSENT: _classify(
            row=_Row(status="running", parent_id="p"), mission=True
        ),
        K.UNKNOWN: _classify(freshest=None),
    }
    for expected, verdict in cases.items():
        assert verdict.klass is expected, f"{expected}: got {verdict.klass}"


def test_ltc_05_precedence_resolves_to_the_higher_candidate() -> None:
    """LTC-05: paused+alive => PAUSED; alive+descendant => ALIVE; park+refuted => WAITING."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    assert _classify(row=_Row(status="paused"), graph=True).klass is K.PAUSED
    parked = _Row(status="waiting_children", parent_id="p")
    assert _classify(
        row=parked, graph=True,
        instance_repo=_FakeInstanceRepo(row=parked, tree=("child-1",)),
        tasks=(_terminal_task("completed"),),
    ).klass is K.ALIVE_EXECUTING
    assert _classify(
        row=parked,
        instance_repo=_FakeInstanceRepo(row=parked, tree=("child-1",)),
        tasks=(_terminal_task("completed"),),
    ).klass is K.WAITING_LEGITIMATE


@pytest.fixture
def sqlite_engine():
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool
    from sqlmodel import SQLModel
    import daemon.repositories.task.models  # noqa: F401 - registers the table

    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


def _insert_task(
    engine: Any, *, instance_id: str, status: str, created_at: datetime,
    heartbeat_at: datetime | None = None, row_id: int = 1,
) -> None:
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO task (id, task_type, instance_id, status, retry_count, "
                "created_at, cancel_requested, retry_scheduled, work_id, is_deferred, "
                "is_background, last_heartbeat_at) VALUES "
                "(:id, 'process_message', :instance_id, :status, 0, :created_at, 0, 0, "
                ":work_id, 0, 0, :heartbeat_at)"
            ),
            {
                "id": row_id,
                "instance_id": instance_id,
                "status": status,
                "created_at": created_at.isoformat(),
                "work_id": f"w-{row_id}",
                "heartbeat_at": heartbeat_at.isoformat() if heartbeat_at else None,
            },
        )


def test_ltc_06_false_positive_completed_latest_at_head(sqlite_engine: Any) -> None:
    """LTC-06: RUNNING + only task COMPLETED with a FRESH heartbeat => STATUS_CLAIM_REFUTED/completed_latest.

    I4(b) is resolved by the BOUND TaskRepository.get_by_instance over real
    in-memory SQLite; the unfiltered heartbeat probe reads the COMPLETED row as
    live, but I2 (durable no-live-work) emptiness routes to precedence 5.
    """
    lt, vocab = _head()
    from daemon.repositories.task.repository import TaskRepository

    repo = TaskRepository(sqlite_engine)
    fresh = FIXED_NOW - timedelta(minutes=2)
    _insert_task(
        sqlite_engine, instance_id="i-ltc06", status="completed",
        created_at=FIXED_NOW - timedelta(hours=1), heartbeat_at=fresh,
    )
    verdict = _classify(
        instance_id="i-ltc06", row=_Row(instance_id="i-ltc06", status="running"),
        task_repo=repo, live_delivery_probe=lambda _i: [], heartbeat=True,
    )
    assert verdict.klass is vocab.LivenessClass.STATUS_CLAIM_REFUTED
    assert verdict.flavor == "completed_latest"


def test_ltc_07_false_negative_live_task_wins() -> None:
    """LTC-07: no terminal witness + a live task with a fresh heartbeat => ALIVE_EXECUTING."""
    lt, vocab = _head()
    verdict = _classify(
        live=("task-1",), heartbeat=True, freshest="2026-11-28T11:30:00+00:00",
        live_delivery_probe=lambda _i: ["task-1"],
    )
    assert verdict.klass is vocab.LivenessClass.ALIVE_EXECUTING
    assert verdict.flavor == "live_task_fresh_heartbeat"


def test_ltc_08_instance_row_fault_yields_unknown() -> None:
    """LTC-08: a raising instance-row probe => UNKNOWN with a probe-fault token, never a class."""
    lt, vocab = _head()
    verdict = _classify(instance_repo=_FakeInstanceRepo(raise_get=True))
    assert verdict.klass is vocab.LivenessClass.UNKNOWN
    assert verdict.unknown_reason and verdict.unknown_reason.startswith("probe-fault:")


def test_ltc_09_live_delivery_fault_yields_unknown() -> None:
    """LTC-09: a raising live-delivery probe => UNKNOWN (candidate ineligible, not false)."""
    lt, vocab = _head()
    verdict = _classify(
        tasks=(_terminal_task("completed"),), raise_delivery=True,
    )
    assert verdict.klass is vocab.LivenessClass.UNKNOWN
    assert verdict.unknown_reason and "list_live_delivery_tasks_for_instance" in verdict.unknown_reason


def test_ltc_10_mission_probe_fault_yields_unknown() -> None:
    """LTC-10: a raising mission probe => UNKNOWN (I5 is inside I10)."""
    lt, vocab = _head()
    row = _Row(status="waiting_children", parent_id="p")
    verdict = _classify(
        row=row, instance_repo=_FakeInstanceRepo(row=row, tree=("child-1",)),
        raise_mission=True,
    )
    assert verdict.klass is vocab.LivenessClass.UNKNOWN
    assert verdict.unknown_reason and "mission_obligation_reader" in verdict.unknown_reason


def test_ltc_11_report_obligation_fault_yields_unknown() -> None:
    """LTC-11: a raising report-obligation probe => UNKNOWN (I10 arm unreadable)."""
    lt, vocab = _head()
    verdict = _classify(
        row=_Row(status="running", parent_id="p"), raise_report=True,
    )
    assert verdict.klass is vocab.LivenessClass.UNKNOWN
    assert verdict.unknown_reason and "report_obligation_probe" in verdict.unknown_reason


def test_ltc_12_unknown_shape_preserves_partial_evidence() -> None:
    """LTC-12: UNKNOWN => flavor None, policy_exempt False, non-empty reasons, partial witnesses."""
    lt, vocab = _head()
    verdict = _classify(tasks=(_terminal_task("completed"),), raise_delivery=True)
    assert verdict.klass is vocab.LivenessClass.UNKNOWN
    assert verdict.flavor is None
    assert verdict.policy_exempt is False
    assert verdict.reasons
    assert verdict.unknown_reason
    assert verdict.witnesses["instance_status"] == "running"
    assert verdict.witnesses["never_dispatched_predicate"] == "filter_never_dispatched_ids"


def test_ltc_13_completed_latest_root_is_exempt() -> None:
    """LTC-13: completed-latest ROOT => policy_exempt True (structural fallback)."""
    lt, vocab = _head()
    verdict = _classify(
        row=_Row(status="running", parent_id=None, source_type="telegram"),
        tasks=(_terminal_task("completed"),),
    )
    assert verdict.klass is vocab.LivenessClass.STATUS_CLAIM_REFUTED
    assert verdict.policy_exempt is True


def test_ltc_14_completed_latest_child_is_not_exempt() -> None:
    """LTC-14: completed-latest CHILD => policy_exempt False + completed_not_landed_child reason."""
    lt, vocab = _head()
    verdict = _classify(
        row=_Row(status="running", parent_id="parent-1", source_type="telegram"),
        tasks=(_terminal_task("completed"),),
    )
    assert verdict.klass is vocab.LivenessClass.STATUS_CLAIM_REFUTED
    assert verdict.policy_exempt is False
    assert "completed_not_landed_child" in verdict.reasons


def test_ltc_15_failed_or_cancelled_latest_is_not_exempt() -> None:
    """LTC-15: failed-or-cancelled-latest => policy_exempt False."""
    lt, vocab = _head()
    verdict = _classify(tasks=(_terminal_task("failed"),))
    assert verdict.klass is vocab.LivenessClass.STATUS_CLAIM_REFUTED
    assert verdict.flavor == "failed_or_cancelled_latest"
    assert verdict.policy_exempt is False


def test_ltc_16_revive_stalled_is_not_exempt() -> None:
    """LTC-16: revive-stalled (running, no live work, no terminal witness) => not exempt."""
    lt, vocab = _head()
    verdict = _classify(
        row=_Row(status="running", parent_id="p"), mission=True,
    )
    assert verdict.klass is vocab.LivenessClass.DELIVERY_CARRIER_ABSENT
    assert verdict.policy_exempt is False


def test_ltc_17_graph_false_alone_never_concludes_negative() -> None:
    """LTC-17: Rule B — graph False alone never yields DELIVERY_CARRIER_ABSENT."""
    lt, vocab = _head()
    verdict = _classify(
        row=_Row(status="running", parent_id="p"), graph=False,
        mission=False, bus=0, report=False, final=False,
    )
    assert verdict.klass is vocab.LivenessClass.UNKNOWN


def test_ltc_18_never_dispatched_uses_canonical_predicate() -> None:
    """LTC-18: the canonical filter_never_dispatched_ids is CALLED and named in witnesses (P-11)."""
    lt, vocab = _head()
    repo = _FakeInstanceRepo(never=("i-1",))
    verdict = _classify(instance_repo=repo)
    assert verdict.klass is vocab.LivenessClass.NEVER_DISPATCHED
    assert repo.never_calls == [["i-1"]]
    assert verdict.witnesses["never_dispatched_predicate"] == "filter_never_dispatched_ids"


def test_ltc_19_freshest_witness_none_is_unknown_not_stale() -> None:
    """LTC-19: freshest_witness_at None => UNKNOWN (no-witness-rows), never 'stale'."""
    lt, vocab = _head()
    verdict = _classify(
        row=_Row(status="running", parent_id="p"), freshest=None,
        mission=False, bus=0, report=False,
    )
    assert verdict.klass is vocab.LivenessClass.UNKNOWN
    assert verdict.unknown_reason == "no-witness-rows"


def test_ltc_20_determinism_same_now_same_verdict() -> None:
    """LTC-20: the same fixture + injected now => the same verdict twice."""
    lt, _ = _head()
    kwargs = dict(tasks=(_terminal_task("completed"),), now=FIXED_NOW)
    assert _verdict_tuple(_classify(**kwargs)) == _verdict_tuple(_classify(**kwargs))


def test_ltc_21_no_probe_exception_escapes() -> None:
    """LTC-21: every probe raised in turn => a verdict, never an exception; UNKNOWN iff required."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    base = dict(tasks=(_terminal_task("completed"),))
    # (probe name, override) — one row per probe I1..I11 + I4(a) + I4(b).
    matrix = [
        ("instance_get", {"instance_repo": _FakeInstanceRepo(raise_get=True)}),
        ("never_dispatched", {"instance_repo": _FakeInstanceRepo(raise_never=True)}),
        ("tree", {"instance_repo": _FakeInstanceRepo(raise_tree=True)}),
        ("live_delivery", {"raise_delivery": True}),
        ("live_heartbeat", {"task_repo": _FakeTaskRepo(tasks=(_terminal_task("completed"),), raise_heartbeat=True)}),
        ("graph", {"raise_graph": True}),
        ("mission", {"raise_mission": True}),
        ("bus", {"raise_bus": True}),
        ("report_obligation", {"raise_report": True}),
        ("final_report", {"raise_final": True}),
        ("terminal_witness", {"task_repo": _FakeTaskRepo(tasks=(), raise_terminal=True)}),
        ("freshest_witness", {"task_repo": _FakeTaskRepo(tasks=(_terminal_task("completed"),), raise_freshest=True)}),
        ("user_facing_root", {"root": _boom}),
    ]
    assert len(matrix) == 13
    required = {"instance_get", "live_delivery", "terminal_witness"}
    for name, override in matrix:
        verdict = _classify(**{**base, **override})
        assert isinstance(verdict, vocab.LivenessVerdict)
        if name in required:
            assert verdict.klass is K.UNKNOWN, name
        else:
            assert verdict.klass is K.STATUS_CLAIM_REFUTED, name


# LTC-22 is a CONTROL: the knob name is assembled at runtime so the pin file
# itself never contains the banned literal (a literal here would self-trip).
_NO_KNOB_TOKEN = "SESSION_IDLE_" + "BY_DESIGN"

# The token above is ALSO the sanctioned Husk Lane ledger classification code
# (DB CHECK-constrained, two-way meaning per the liveness plan-overview).
# LTC-22 guards against that token being turned into a configuration knob /
# setting / env key — NOT against the classification code itself. The 4 files
# below legitimately carry the sanctioned code and are skipped by BASENAME.
_HUSK_CLASSIFICATION_ALLOWLIST = {
    "husk_recovery.py",
    "models.py",
    "test_husk_recovery_class4_feed.py",
    "test_husk_recovery_class4.py",
}


def test_ltc_22_no_session_idle_by_design_knob() -> None:
    """LTC-22: CONTROL — the no-knob token appears nowhere in daemon/ or tests/."""
    hits = []
    for base in (Path(_REPO_ROOT) / "daemon", Path(_REPO_ROOT) / "tests"):
        for path in base.rglob("*.py"):
            if path.name in _HUSK_CLASSIFICATION_ALLOWLIST:
                continue
            if _NO_KNOB_TOKEN in path.read_text(encoding="utf-8", errors="ignore"):
                hits.append(str(path))
    assert hits == []


def test_ltc_23_tri_state_root_probe() -> None:
    """LTC-23: probe None => structural; False => not exempt; raise => not exempt, class unchanged."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    root_row = _Row(status="running", parent_id=None, source_type="telegram")
    kwargs = dict(row=root_row, tasks=(_terminal_task("completed"),))

    v_none = _classify(**kwargs, root=None)
    assert v_none.klass is K.STATUS_CLAIM_REFUTED and v_none.policy_exempt is True
    assert v_none.witnesses["user_facing_root_probe"] == "none"

    v_false = _classify(**kwargs, root=lambda _i: False)
    assert v_false.klass is K.STATUS_CLAIM_REFUTED and v_false.policy_exempt is False
    assert v_false.witnesses["user_facing_root_probe"] == "false"

    v_fault = _classify(**kwargs, root=_boom)
    assert v_fault.klass is K.STATUS_CLAIM_REFUTED  # class unchanged
    assert v_fault.policy_exempt is False
    assert any("user_facing_root_probe" in r for r in v_fault.reasons)
    assert v_fault.witnesses["user_facing_root_probe"].startswith("fault:")


def test_ltc_24_rename_applied_at_value_level() -> None:
    """LTC-24: neutral values only; former names are never members or values."""
    _, vocab = _head()
    values = set(vocab.LIVENESS_CLASS_VALUES)
    assert {"status_claim_refuted", "delivery_carrier_absent"} <= values
    assert not ({"class_1_reconcilable_lie", "class_2_carrier_minting_failure"} & values)
    members = {m.name for m in vocab.LivenessClass}
    assert {"STATUS_CLAIM_REFUTED", "DELIVERY_CARRIER_ABSENT"} <= members
    assert not ({"CLASS_1_RECONCILABLE_LIE", "CLASS_2_CARRIER_MINTING_FAILURE"} & members)


def test_ltc_25_instance_row_read_as_orm_object() -> None:
    """LTC-25: the fixture row has .status and NO __getitem__; the class is still reached."""
    lt, vocab = _head()
    row = _Row(status="paused")
    assert not hasattr(row, "__getitem__")
    verdict = _classify(row=row)
    assert verdict.klass is vocab.LivenessClass.PAUSED


def test_ltc_26_source_type_read_from_metadata_fails_closed() -> None:
    """LTC-26: metadata source_type telegram => exempt; a non-str source_type => not exempt."""
    lt, vocab = _head()
    root = _Row(status="running", parent_id=None, source_type="telegram")
    assert _classify(row=root, tasks=(_terminal_task("completed"),)).policy_exempt is True
    bad = _Row(status="running", parent_id=None, source_type=42)
    verdict = _classify(row=bad, tasks=(_terminal_task("completed"),))
    assert verdict.klass is vocab.LivenessClass.STATUS_CLAIM_REFUTED
    assert verdict.policy_exempt is False


def test_ltc_27_final_report_probe_fault_yields_unknown() -> None:
    """LTC-27: raising final_report_probe => DELIVERY_CARRIER_ABSENT ineligible => UNKNOWN."""
    lt, vocab = _head()
    verdict = _classify(
        row=_Row(status="running", parent_id="p"), raise_final=True,
    )
    assert verdict.klass is vocab.LivenessClass.UNKNOWN
    assert verdict.unknown_reason and "final_report_probe" in verdict.unknown_reason


def test_ltc_28_bus_pending_probe_fault_yields_unknown() -> None:
    """LTC-28: raising bus_pending_probe => I10 fault => precedence 6 ineligible => UNKNOWN."""
    lt, vocab = _head()
    verdict = _classify(
        row=_Row(status="running", parent_id="p"), raise_bus=True,
    )
    assert verdict.klass is vocab.LivenessClass.UNKNOWN
    assert verdict.unknown_reason and "bus_pending_probe" in verdict.unknown_reason


def test_ltc_29_all_conditions_reach_delivery_carrier_absent() -> None:
    """LTC-29 NON-VACUITY: the all-conditions fixture ACTUALLY lands in DELIVERY_CARRIER_ABSENT/no_carrier_running.

    status running, graph False, I2 empty, I9 False, I10 True, NO terminal
    witness => precedence 5 ineligible => precedence 6 reached.
    """
    lt, vocab = _head()
    verdict = _classify(
        row=_Row(status="running", parent_id="p"), graph=False,
        mission=True, bus=0, report=False, final=False, tasks=(),
    )
    assert verdict.klass is vocab.LivenessClass.DELIVERY_CARRIER_ABSENT
    assert verdict.flavor == "no_carrier_running"


# ─────────────────────────────────────────────────────────────────────────────
# PIN-1 .. PIN-6 — vocabulary adoptability (plan-overview §8.6)
# ─────────────────────────────────────────────────────────────────────────────

def test_pin_1_leaf_imports_nothing_from_daemon() -> None:
    """PIN-1: AST over the leaf — zero daemon.* imports (VC-5)."""
    _, vocab = _head()
    imports = _own_imports(Path(vocab.__file__).resolve())
    assert not [n for n in imports if n == "daemon" or n.startswith("daemon.")]


def test_pin_2_partition_totality() -> None:
    """PIN-2: every fixture yields exactly one frozen class; unknown is the only residual."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    fixtures = [
        _classify(graph=True),
        _classify(row=_Row(status="paused")),
        _classify(instance_repo=_FakeInstanceRepo(never=("i-1",))),
        _classify(tasks=(_terminal_task("completed"),)),
        _classify(row=_Row(status="running", parent_id="p"), mission=True),
        _classify(freshest=None),
    ]
    for verdict in fixtures:
        assert verdict.klass.value in vocab.LIVENESS_CLASS_VALUES
    assert K.UNKNOWN in [v.klass for v in fixtures]


def test_pin_3_no_class_from_a_non_durable_probe_alone() -> None:
    """PIN-3: durable core — graph False alone yields UNKNOWN; durable witness decides."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    assert _classify(
        row=_Row(status="running", parent_id="p"), graph=False, mission=False,
    ).klass is K.UNKNOWN
    assert _classify(tasks=(_terminal_task("completed"),)).klass is K.STATUS_CLAIM_REFUTED


def test_pin_4_vocabulary_carries_no_consumer_policy() -> None:
    """PIN-4: VC-1 — no policy token on enum/flavor/reason; policy_exempt is derived, not a member."""
    _, vocab = _head()
    banned = ("exempt", "policy", "gate", "block", "allow", "deny")
    surface = list(vocab.LIVENESS_CLASS_VALUES) + list(vocab.FROZEN_FLAVOR_TOKENS) + list(vocab.REASON_TOKENS)
    assert not [tok for tok in surface if any(word in tok.lower() for word in banned)]
    assert not [m.name for m in vocab.LivenessClass if "EXEMPT" in m.name or "POLICY" in m.name]


def test_pin_5_chat_source_taxonomy_parity() -> None:
    """PIN-5: the classifier's mirror == SQLModelInstanceRepository.CHAT_SOURCE_TYPES == USER_ORIGIN_CHAT_SOURCE_TYPES."""
    lt, _ = _head()
    from daemon.repositories.instance.repository import SQLModelInstanceRepository
    from daemon.tools.upgrade_journal import USER_ORIGIN_CHAT_SOURCE_TYPES

    assert set(lt.CHAT_SOURCE_TYPES_FOR_ROOT_MIRROR) == set(SQLModelInstanceRepository.CHAT_SOURCE_TYPES)
    assert set(lt.CHAT_SOURCE_TYPES_FOR_ROOT_MIRROR) == set(USER_ORIGIN_CHAT_SOURCE_TYPES)


# The documented leg→class reference from plan-overview §8.6 (VC-6 / PIN-6, R-14 partial).
_DOCUMENTED_LEG_TABLE = (
    ("L1 bus", "waiting_legitimate", "bus_obligation", ""),
    ("L2 mission", "waiting_legitimate", "mission_commission", ""),
    ("L3 tree-liveness", "waiting_legitimate", "live_descendants", ""),
    ("L4 pending_count", None, None, "VC-3 gap"),
    ("L5 obligations", "waiting_legitimate", "report_obligation", "R-14 residual"),
    ("L6 freshness", None, None, ""),
)
_DOCUMENTED_WAKE_TABLE = (
    ("live_delivery_task", "alive_executing", "live_task_fresh_heartbeat", ""),
    ("armed_job_watch", None, None, "VC-3 gap"),
    ("open_report_obligation", "waiting_legitimate", "report_obligation", ""),
    ("resumable_descendant", "waiting_legitimate", "live_descendants", ""),
    ("unsettled_mission_commission", "waiting_legitimate", "mission_commission", ""),
)


def test_pin_6_documented_leg_class_table_cells_are_valid() -> None:
    """PIN-6 PARTIAL: documented table cells are valid tokens; L5 carries the R-14 marker."""
    _, vocab = _head()
    for row in (*_DOCUMENTED_LEG_TABLE, *_DOCUMENTED_WAKE_TABLE):
        _leg, klass, flavor, marker = row
        if klass is not None:
            assert klass in vocab.LIVENESS_CLASS_VALUES
        if flavor is not None:
            assert flavor in vocab.FROZEN_FLAVOR_TOKENS
    l5 = next(r for r in _DOCUMENTED_LEG_TABLE if r[0] == "L5 obligations")
    assert "R-14" in l5[3]


# ─────────────────────────────────────────────────────────────────────────────
# Extra local coverage (not §4 pins): fleet surface + drift sink read-side contract
# ─────────────────────────────────────────────────────────────────────────────

def test_fleet_returns_one_ordered_verdict_per_id_including_missing() -> None:
    """P1-3: one verdict per requested id in order; an unreadable id is UNKNOWN, never dropped."""
    lt, vocab = _head()

    class _FleetRepo:
        def get(self, iid: str) -> _Row | None:
            return _Row(instance_id=iid) if iid == "a" else None

        def filter_never_dispatched_ids(self, ids: list[str]) -> set[str]:
            return set()

        def get_tree_ids_permanent(self, iid: str) -> list[str]:
            return []

    verdicts = lt.classify_fleet_liveness(
        instance_ids=["a", "b", "c"],
        instance_repository=_FleetRepo(),
        task_repository=_FakeTaskRepo(tasks=(_terminal_task("completed"),)),
        graph_task_probe=lambda _i: False,
        live_delivery_probe=lambda _i: [],
        mission_obligation_reader=lambda _i: False,
        report_obligation_probe=lambda _i: False,
        bus_pending_probe=lambda _i: 0,
        final_report_probe=lambda _p, _c: False,
        now=FIXED_NOW,
    )
    assert [v.instance_id for v in verdicts] == ["a", "b", "c"]
    assert verdicts[0].klass is not vocab.LivenessClass.UNKNOWN
    assert verdicts[2].klass is vocab.LivenessClass.UNKNOWN


def test_read_non_terminal_uses_canonical_terminal_set() -> None:
    """P1-3: read_non_terminal_instance_ids re-applies TERMINAL_INSTANCE_STATUSES."""
    lt, _ = _head()
    from daemon.constants import TERMINAL_INSTANCE_STATUSES

    class _Repo:
        def find_non_terminal_instance_ids(self) -> list[str]:
            return ["a", "b"]

        def get_statuses(self, ids: list[str]) -> dict[str, str]:
            return {"a": "running", "b": "completed"}

    assert lt.read_non_terminal_instance_ids(instance_repository=_Repo()) == ["a"]
    assert "completed" in TERMINAL_INSTANCE_STATUSES


def test_drift_sink_maps_terminal_witness_and_observes_root_failure_once() -> None:
    """P1-1: the sink derives latest_terminal_state from the bound source and counts once."""
    lt, vocab = _head()
    seen: list[Any] = []
    sink = lt.LivenessDriftSink(
        on_verdict=seen.append,
        task_repository=_FakeTaskRepo(tasks=(_terminal_task("failed"),)),
        instance_repository=_FakeInstanceRepo(row=_Row(instance_id="root-1", parent_id=None)),
    )
    drift: dict[str, Any] = {
        "instance_id": "root-1", "status": "running", "work_id": "w-1", "detected_at": FIXED_NOW,
    }
    verdict = sink(drift)
    assert drift["latest_terminal_state"] == "failed"
    assert verdict.klass is vocab.LivenessClass.STATUS_CLAIM_REFUTED
    assert verdict.flavor == "failed_or_cancelled_latest"
    assert verdict.policy_exempt is False
    assert verdict.reasons == ["turn-mirror drift: instance root-1 is running without an in-flight task"]
    assert drift["root_failure_unlanded"] == 1
    sink(drift)
    assert drift["root_failure_unlanded"] == 2  # counter grows, WARNING emitted once
    assert len(seen) == 2


def test_ltc_sink_no_root_failure_observation_when_parent_proof_unreadable() -> None:
    """LOCAL PIN: an UNKNOWN parent_id read never authorizes a root-failure observation.

    head-GREEN: a faulting (or absent) instance-repository read, fed a RUNNING
    drift with a failed latest terminal task, yields NO counter and NO warning.
    base-RED: the sink module does not exist at base -> IMPORT FAILURE (WEAK red,
    not behavioural evidence).  Mutation: treat the fault path as a proven ROOT
    (the pre-fix behaviour) -> this pin goes RED.
    """
    lt, vocab = _head()

    class _FaultingInstanceRepo:
        def get(self, instance_id: str) -> Any:
            raise RuntimeError("parent proof unavailable")

    class _Logger:
        def __init__(self) -> None:
            self.warnings: list[Any] = []

        def warning(self, *args: Any, **kwargs: Any) -> None:
            self.warnings.append(args)

    class _NoneReturningInstanceRepo:
        def get(self, instance_id: str) -> Any:
            return None

    for repo in (None, _FaultingInstanceRepo(), _NoneReturningInstanceRepo()):
        seen: list[Any] = []
        logger = _Logger()
        sink = lt.LivenessDriftSink(
            on_verdict=seen.append,
            task_repository=_FakeTaskRepo(tasks=(_terminal_task("failed"),)),
            instance_repository=repo,
            logger=logger,
        )
        drift: dict[str, Any] = {
            "instance_id": "child-unknown-1", "status": "running",
            "work_id": "w-1", "detected_at": FIXED_NOW,
        }
        verdict = sink(drift)
        assert verdict.klass is vocab.LivenessClass.STATUS_CLAIM_REFUTED
        assert verdict.flavor == "failed_or_cancelled_latest"
        assert verdict.policy_exempt is False
        assert "root_failure_unlanded" not in drift
        assert logger.warnings == []
        assert len(seen) == 1
        assert sink._parent_id(drift) == (False, None)


# ─────────────────────────────────────────────────────────────────────────────
# C1 — descendants filtered (terminal + ghost + faulted) — P1-fix
# ─────────────────────────────────────────────────────────────────────────────
class _C1InstanceRepo:
    def __init__(
        self,
        *,
        instance_status: str = "waiting_children",
        descendant_status: str | None = "running",
        descendant_raises: bool = False,
        never: tuple[str, ...] = (),
        tree: tuple[str, ...] = (),
    ) -> None:
        self.instance_status = instance_status
        self.descendant_status = descendant_status
        self.descendant_raises = descendant_raises
        self.never = set(never)
        self.tree = list(tree)
        self.never_calls: list[list[str]] = []

    def get(self, instance_id: str) -> Any:
        if instance_id == "i-1":
            return _Row(instance_id=instance_id, status=self.instance_status, parent_id="p")
        if self.descendant_raises:
            raise RuntimeError("descendant read fault")
        return _Row(instance_id=instance_id, status=self.descendant_status or "running", parent_id="p")

    def filter_never_dispatched_ids(self, instance_ids: list[str]) -> set[str]:
        self.never_calls.append(list(instance_ids))
        return self.never & set(instance_ids)

    def get_tree_ids_permanent(self, instance_id: str) -> list[str]:
        return list(self.tree)

    def find_non_terminal_instance_ids(self) -> list[str]:
        return ["i-1"]

    def get_statuses(self, ids: list[str]) -> dict[str, str]:
        return {"i-1": self.instance_status}


def test_ltc_c1_terminal_descendant_does_not_count() -> None:
    """C1: a terminal-only descendant does not make WAITING_LEGITIMATE."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    repo = _C1InstanceRepo(instance_status="waiting_children", descendant_status="completed",
                            tree=("term-child",))
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is K.UNKNOWN
    assert verdict.unknown_reason == "no-candidate-matched"
    assert verdict.witnesses["live_descendant_count"] == 0
    assert verdict.witnesses["live_descendant_ids"] == []
    assert verdict.witnesses["excluded_terminal"] == 1


def test_ltc_c1_ghost_descendant_does_not_count() -> None:
    """C1: a ghost (never-dispatched) descendant does not make WAITING_LEGITIMATE."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    repo = _C1InstanceRepo(instance_status="waiting_children", descendant_status="running",
                            never=("ghost-child",), tree=("ghost-child",))
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is K.UNKNOWN
    assert verdict.unknown_reason == "no-candidate-matched"
    assert verdict.witnesses["live_descendant_count"] == 0
    assert verdict.witnesses["live_descendant_ids"] == []
    assert verdict.witnesses["excluded_ghost"] == 1


def test_ltc_c1_faulted_descendant_closes_arm() -> None:
    """C1: a read fault on any descendant fails the WAITING arm CLOSED (Rule A)."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    repo = _C1InstanceRepo(instance_status="waiting_children", descendant_raises=True,
                            tree=("faulty-child",))
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is K.UNKNOWN
    assert verdict.unknown_reason == "probe-fault:instance_repository.get(descendant):RuntimeError"
    assert any("instance_repository.get(descendant)" in r for r in verdict.reasons)
    assert verdict.witnesses["live_descendant_count"] is None
    assert verdict.witnesses["live_descendant_ids"] is None
    assert verdict.witnesses["descendant_fault_probe"] == "instance_repository.get(descendant)"
    assert verdict.witnesses["descendant_fault_id"] == "faulty-child"


# ─────────────────────────────────────────────────────────────────────────────
# C2 — root no-parent-pair is NOT a fault — P1-fix
# ─────────────────────────────────────────────────────────────────────────────
def test_ltc_c2_root_unknown_no_parent_pair() -> None:
    """C2: a root (empty parent_id) UNKNOWN reports no-witness-rows / no-candidate-matched verbatim."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    v1 = _classify(
        row=_Row(instance_id="i-1", status="running", parent_id=None),
        freshest=None, mission=False, bus=0, report=False, final=False,
    )
    assert v1.klass is K.UNKNOWN
    assert v1.unknown_reason == "no-witness-rows"

    v2 = _classify(
        row=_Row(instance_id="i-1", status="running", parent_id=None),
        freshest="2026-11-28T11:00:00+00:00", mission=False, bus=0, report=False, final=False,
    )
    assert v2.klass is K.UNKNOWN
    assert v2.unknown_reason == "no-candidate-matched"


# ─────────────────────────────────────────────────────────────────────────────
# G2 — healthy root (empty parent_id) carries NO no-parent-pair fault token
# ─────────────────────────────────────────────────────────────────────────────
def test_ltc_c2_healthy_root_no_no_parent_pair_token() -> None:
    """G2: a root with a decidable (WAITING_LEGITIMATE) verdict has no no-parent-pair fault token in reasons."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    repo = _FakeInstanceRepo(row=_Row(instance_id="i-1", status="waiting_children", parent_id=None),
                             tree=("child-1",))
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id=None),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is K.WAITING_LEGITIMATE
    assert not any("no-parent-pair" in r for r in verdict.reasons)
    assert not any("probe-fault:" in r and "no-parent-pair" in r for r in verdict.reasons)


# ─────────────────────────────────────────────────────────────────────────────
# D5 — O1: missing instance row yields no-candidate-matched (no probe-fault token)
# ─────────────────────────────────────────────────────────────────────────────
class _NullInstanceRepo:
    def get(self, instance_id: str) -> Any:
        return None

    def filter_never_dispatched_ids(self, instance_ids: list[str]) -> set[str]:
        return set()

    def get_tree_ids_permanent(self, instance_id: str) -> list[str]:
        return []

    def find_non_terminal_instance_ids(self) -> list[str]:
        return []

    def get_statuses(self, ids: list[str]) -> dict[str, str]:
        return {}


def test_ltc_o1_missing_instance_row_is_no_candidate_matched() -> None:
    """D5: a missing instance row => UNKNOWN / no-candidate-matched, no probe-fault token."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    verdict = _classify(instance_repo=_NullInstanceRepo())
    assert verdict.klass is K.UNKNOWN
    assert verdict.unknown_reason == "no-candidate-matched"
    assert not any("probe-fault:" in r for r in verdict.reasons)


# ─────────────────────────────────────────────────────────────────────────────
# F4 (b) — ghost-filter fault closes the arm
# ─────────────────────────────────────────────────────────────────────────────
class _GhostFilterFaultingInstanceRepo(_C1InstanceRepo):
    def filter_never_dispatched_ids(self, instance_ids: list[str]) -> set[str]:
        raise RuntimeError("ghost filter fault")


def test_ltc_c1_ghost_filter_fault_closes_arm() -> None:
    """F4 (b): a raising filter_never_dispatched_ids (descendants) closes the arm."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    repo = _GhostFilterFaultingInstanceRepo(instance_status="waiting_children", descendant_status="running",
                                            tree=("child-1",))
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is K.UNKNOWN
    assert verdict.unknown_reason == "probe-fault:instance_repository.filter_never_dispatched_ids(descendants):RuntimeError"
    assert any("instance_repository.filter_never_dispatched_ids(descendants)" in r for r in verdict.reasons)
    assert verdict.witnesses["live_descendant_count"] is None
    assert verdict.witnesses["live_descendant_ids"] is None
    assert verdict.witnesses["descendant_fault_probe"] == "instance_repository.filter_never_dispatched_ids(descendants)"


# ─────────────────────────────────────────────────────────────────────────────
# F4 (c) — absent descendant row counted, not faulted
# ─────────────────────────────────────────────────────────────────────────────
class _AbsentDescendantInstanceRepo(_C1InstanceRepo):
    def get(self, instance_id: str) -> Any:
        if instance_id == "i-1":
            return _Row(instance_id=instance_id, status="waiting_children", parent_id="p")
        return None


def test_ltc_c1_absent_descendant_row_counted_not_faulted() -> None:
    """F4 (c): an enumerated descendant whose get returns None is counted, not faulted."""
    lt, vocab = _head()
    K = vocab.LivenessClass
    repo = _AbsentDescendantInstanceRepo(instance_status="waiting_children", descendant_status="running",
                                        tree=("absent-child",))
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is K.UNKNOWN
    assert verdict.unknown_reason == "no-candidate-matched"
    assert not any("probe-fault:" in r for r in verdict.reasons)
    assert verdict.witnesses["excluded_row_absent"] == 1
    assert verdict.witnesses["live_descendant_count"] == 0
    assert verdict.witnesses["live_descendant_ids"] == []


# ─────────────────────────────────────────────────────────────────────────────
# RIDER B — witness-shape / fail-open seams (approved re-review, HIGHEST PRIORITY)
# ─────────────────────────────────────────────────────────────────────────────

class _NoneReturningGhostFilterRepo(_C1InstanceRepo):
    """B1: a repository contract breach — filter_never_dispatched_ids returns None.

    ``None`` means cannot-decide, never "verified no ghosts" (POK liveness-02:
    0/[] = verified absent, None = cannot decide).
    """

    def filter_never_dispatched_ids(self, instance_ids: list[str]) -> set[str] | None:
        self.never_calls.append(list(instance_ids))
        return None


def test_ltc_b1_ghost_filter_none_value_is_fault_not_verified_absent() -> None:
    """B1: ghost filter returns None => arm CLOSED, UNKNOWN + NoneValue fault token.

    Pre-rider the None was coerced via ``or []`` into *verified no ghosts*, so a
    never-dispatched child with a non-terminal status counted LIVE and produced a
    false WAITING_LEGITIMATE — the C1 masking direction.  Fail-closed is correct
    unconditionally, whether or not the repository can return None today.
    """
    lt, vocab = _head()
    K = vocab.LivenessClass
    repo = _NoneReturningGhostFilterRepo(
        instance_status="waiting_children", descendant_status="running", tree=("child-1",)
    )
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is K.UNKNOWN
    assert verdict.unknown_reason == (
        "probe-fault:instance_repository.filter_never_dispatched_ids(descendants):NoneValue"
    )
    assert any("filter_never_dispatched_ids(descendants):NoneValue" in r for r in verdict.reasons)
    assert verdict.witnesses["live_descendant_ids"] is None
    assert verdict.witnesses["live_descendant_count"] is None


def test_ltc_b2_ghost_fault_excluded_witnesses_are_none_not_zero() -> None:
    """B2: under a ghost-filter fault the four excluded_* witnesses are None, NOT 0.

    The descendant loop never ran (the ghosts probe faulted before it), so a
    freshly-initialised 0 asserts "verified zero excluded" beside a fault token —
    the exact 0-vs-None anti-pattern of POK liveness-02.  Ghosts fault => all four
    counters are None.  (Row/status faults ran the loop partially: real partial
    counters persist — that half is pinned by the row-fault pin's counter
    semantics, not here.)
    """
    lt, vocab = _head()
    K = vocab.LivenessClass
    rows = _Row(instance_id="i-1", status="waiting_children", parent_id="p")
    for repo in (
        _GhostFilterFaultingInstanceRepo(  # raise path
            instance_status="waiting_children", descendant_status="running", tree=("child-1",)
        ),
        _NoneReturningGhostFilterRepo(  # NoneValue path
            instance_status="waiting_children", descendant_status="running", tree=("child-1",)
        ),
    ):
        verdict = _classify(
            row=rows, instance_repo=repo, mission=False, bus=0, report=False,
            freshest="2026-11-28T11:00:00+00:00",
        )
        assert verdict.klass is K.UNKNOWN
        for key in (
            "excluded_terminal", "excluded_ghost",
            "excluded_missing_or_unknown_status", "excluded_row_absent",
        ):
            assert verdict.witnesses[key] is None, (
                f"{key} must be None under a ghosts fault (loop never ran), "
                f"got {verdict.witnesses[key]!r}"
            )


def test_ltc_b3_missing_row_with_freshest_none_is_no_candidate_matched() -> None:
    """B3: reason-pick order faults -> row_missing -> freshest-None -> default.

    A missing instance row with an honest freshness probe returning None (the
    production path for a nonexistent id) must yield no-candidate-matched, not
    no-witness-rows.  Pre-rider the freshest-None branch shadowed the missing-row
    case because the O1 pin only exercised the freshest-present default fixture.
    """
    lt, vocab = _head()
    K = vocab.LivenessClass
    verdict = _classify(instance_repo=_NullInstanceRepo(), freshest=None)
    assert verdict.klass is K.UNKNOWN
    assert verdict.unknown_reason == "no-candidate-matched"
    assert not any("no-witness-rows" in r for r in verdict.reasons)


# ─────────────────────────────────────────────────────────────────────────────
# RIDER A — pins for the four bundled fixes that shipped WITHOUT pins (C4)
# ─────────────────────────────────────────────────────────────────────────────

def test_ltc_a1_reader_consumes_bound_source_order_no_reader_tiebreak() -> None:
    """A1 / R2: the FIRST terminal row in BOUND source order is the freshest.

    Feeds an explicit source order (failed@t-2h BEFORE completed@t-1h) through a
    fake repository: the reader must consume rows as given and re-derive NO
    ordering of its own.  A reader-side ``(iso(created_at), id)`` re-sort flips
    the flavor to completed_latest — that flip is this pin's mutation leg.  The
    real ``TaskRepository.get_by_instance`` ordering (created_at DESC, id DESC)
    is pinned at the repository itself (PIN-SRS-C1I-TIEBREAK);
    ``task/repository.py`` is concurrently edited by another lane, so this file
    pins the READER contract (source-order passthrough) — deliberately not a
    second copy of the SQL ordering.
    """
    lt, vocab = _head()
    failed_first = (
        _TaskRow(1, "failed", FIXED_NOW - timedelta(hours=2)),
        _TaskRow(2, "completed", FIXED_NOW - timedelta(hours=1)),
    )
    verdict = _classify(tasks=failed_first)
    assert verdict.klass is vocab.LivenessClass.STATUS_CLAIM_REFUTED
    assert verdict.flavor == "failed_or_cancelled_latest"


def test_ltc_a2_tree_size_witness_excludes_self() -> None:
    """A2 / O6: the tree_size witness excludes the instance itself.

    The O6 fix filtered ``instance_id`` out of ``get_tree_ids_permanent``
    output; no fixture ever placed the id in tree_ids and no pin asserted the
    witness at all.  tree=("i-1", "child-1") => tree_size == 1.
    """
    lt, vocab = _head()
    repo = _C1InstanceRepo(instance_status="waiting_children", tree=("i-1", "child-1"))
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.witnesses["tree_size"] == 1


def test_ltc_a3_root_completed_latest_reasons_empty() -> None:
    """A3 / O3: a root completed-latest verdict carries NO reasons (O3 legs unpinned).

    Root (empty parent_id) + non-chat source_type (structural fallback False,
    parent_id falsy => no completed_not_landed_child reason) + completed-latest
    => STATUS_CLAIM_REFUTED / completed_latest / policy_exempt False /
    reasons == [].
    """
    lt, vocab = _head()
    K = vocab.LivenessClass
    verdict = _classify(
        row=_Row(instance_id="i-1", status="running", parent_id=None, source_type="api"),
        tasks=(_terminal_task("completed"),),
    )
    assert verdict.klass is K.STATUS_CLAIM_REFUTED
    assert verdict.flavor == "completed_latest"
    assert verdict.policy_exempt is False
    assert verdict.reasons == []


def test_ltc_a4_predicate_witnesses_absent_under_never_fault() -> None:
    """A4 / O5: NO predicate witness is written when its probe faulted.

    A ``_P_NEVER`` fault (the fake raises on every filter call: the descendant
    site faults ``_P_DESC_GHOSTS`` and the root site faults ``_P_NEVER``) must
    leave BOTH predicate witnesses absent — never silently present.
    """
    lt, vocab = _head()
    repo = _FakeInstanceRepo(never=("i-1",), raise_never=True, tree=("child-1",))
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is vocab.LivenessClass.UNKNOWN
    assert "never_dispatched_predicate" not in verdict.witnesses
    assert "never_dispatched_predicate_descendants" not in verdict.witnesses


# ─────────────────────────────────────────────────────────────────────────────
# RIDER C-def — descendant status vocabulary: fault, not live, not exclusion
# ─────────────────────────────────────────────────────────────────────────────

def test_ltc_cdef_unknown_descendant_status_is_a_fault_not_live() -> None:
    """C-def: a non-None status OUTSIDE the known instance-status vocabulary => FAULT.

    Silently-live is the masking direction; silently-excluded manufactures a
    false STATUS_CLAIM_REFUTED; cannot-decide (arm CLOSED, UNKNOWN) is the only
    honest answer for corrupt data.  The fault token carries the offending
    status value AND the offending instance id; the arm closes exactly like the
    other row faults.
    """
    lt, vocab = _head()
    K = vocab.LivenessClass
    repo = _C1InstanceRepo(
        instance_status="waiting_children", descendant_status="transmogrified",
        tree=("weird-child",),
    )
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is K.UNKNOWN
    assert verdict.unknown_reason == (
        "probe-fault:instance_repository.get(descendant).status"
        ":UnknownStatus:transmogrified:weird-child"
    )
    assert verdict.witnesses["live_descendant_ids"] is None
    assert verdict.witnesses["live_descendant_count"] is None
    assert verdict.witnesses["descendant_fault_probe"] == (
        "instance_repository.get(descendant).status"
    )
    assert verdict.witnesses["descendant_fault_id"] == "weird-child"


def test_ltc_cdef_known_status_vocabulary_covers_instance_status_enum() -> None:
    """C-def: the classifier's known-status mirror == the full InstanceStatus enum.

    The module cannot import daemon.repositories (LTC-01), so the vocabulary is
    the canonical constants union (daemon.constants TERMINAL ∪ ALIVE — the
    repo's documented single canonical home, values mirror the enum) plus the
    documented InstanceStatus.WAITING mirror literal — the same mirror pattern
    as CHAT_SOURCE_TYPES_FOR_ROOT_MIRROR.  This pin pins the mirror's
    completeness against the enum itself (the PIN-5 pattern).
    """
    lt, _ = _head()
    from daemon.repositories.instance.models import InstanceStatus

    assert lt.KNOWN_INSTANCE_STATUSES == {s.value for s in InstanceStatus}


def test_ltc_paused_descendant_counts_live() -> None:
    """LEADER RULING (rider C-def): a PAUSED descendant counts LIVE.

    A paused child is genuinely unfinished work the parent waits on — it is
    resumable, not terminal (ALIVE_INSTANCE_STATUSES, not TERMINAL).  The
    parent's WAITING arm therefore treats a paused descendant as live evidence.
    Mutation leg: excluding paused from live REDs this pin.
    """
    lt, vocab = _head()
    K = vocab.LivenessClass
    repo = _C1InstanceRepo(
        instance_status="waiting_children", descendant_status="paused",
        tree=("paused-child",),
    )
    verdict = _classify(
        row=_Row(instance_id="i-1", status="waiting_children", parent_id="p"),
        instance_repo=repo, mission=False, bus=0, report=False,
        freshest="2026-11-28T11:00:00+00:00",
    )
    assert verdict.klass is K.WAITING_LEGITIMATE
    assert verdict.flavor == "live_descendants"
    assert verdict.witnesses["live_descendant_ids"] == ["paused-child"]
    assert verdict.witnesses["excluded_terminal"] == 0
