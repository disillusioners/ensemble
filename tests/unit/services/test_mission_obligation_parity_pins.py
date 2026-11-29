"""Mission-obligation parity pins (F2-H / FC-6 / F2-G) — Phase 2, task P2-9c.

The root-completion gate (``daemon/services/child_reports.py``) and the
mission→instance re-evaluation hook (``daemon/services/report_delivery_recovery.py``)
must read ONE authoritative mission-obligation fact — P1's
``read_mission_obligation`` / ``anchor_has_unsettled_commission``
(``daemon/services/mission_record_reads.py``).

This file carries FOURTEEN named pins (the WAVE-1 subset of the F2-H /
FC-6 / F2-G families — the F2-B / F2-C / S-3 pins belong to the WAVE-2
wave and are NOT written here):

* **F2-H** (2 pins) — the gate's POLARITY is unchanged (F-CORE): the
  ``MISSION_READ_UNKNOWN`` sentinel still means **PROCEED**, the bus leg
  still fails OPEN, the member-probe-error leg still HOLDS, and the mode
  ladder is INHERITED from the shared primitive (never re-applied here).
* **FC-6** (1 pin) — P2's ``child_reports.py`` diff is ONE hunk inside the
  ``:3395-3435`` band, the caller at ``:3555-3559`` is byte-identical to
  the committed base, and the band intersects NO landed F-REVIVE hunk.
* **F2-G** (10 pins) — the re-evaluation hook: it fires exactly once, it
  never loops, the loop-safety constraints hold (LS-1…LS-6, authoritative
  in ``phase2-plan.md`` D2-9b), the **ANCHOR** (never the commissioner) is
  woken, and the LANE-6 EXCEPTION header names BOTH sanctioned direct
  ``enqueue_message`` callers.

THREE-LEG EVIDENCE DISCIPLINE (plan-overview §10):

* **head-GREEN** — GREEN at the lane head;
* **base-RED** — the HEAD test file copied onto base ``3b71dd0c3`` in a
  REAL git worktree, run with ``PYTHONPATH=<base>`` ⇒ RED. Every
  base-RED here is a PER-TEST BEHAVIOURAL RED (an assertion failure),
  never a collection crash: the HEAD-only symbols
  (``read_mission_obligation``, ``anchor_has_unsettled_commission``,
  ``MISSION_SETTLED_WAKE_SOURCE``, ``_re_evaluate_mission_anchor`` and
  the new lane counters) are referenced INSIDE test bodies or through
  ``getattr``/``hasattr`` — NEVER at module import time;
* **mutation** — in a throwaway copy AT HEAD, mutate ONLY the
  discriminating behaviour ⇒ the pin goes RED (a mutation that does NOT
  flip the pin is a FAIL — the pin would be vacuous).

CONTROL ROWS (GREEN at base — declared, and proven by their MUTATION leg):
``PIN-F2H-01``, ``PIN-F2H-02``, ``PIN-F2G-02``, ``PIN-F2G-03``,
``PIN-F2G-05``, ``PIN-F2G-06``, ``PIN-F2G-07``.

IMPORT PROVENANCE (AUTHORITATIVE — plan-overview §10, the base-leg step):
this file asserts, AT COLLECTION TIME and BEFORE importing anything from
``daemon.services.*``, that the ``daemon`` package itself resolves under
the repo root derived from THIS FILE'S OWN path, and it prints the
resolved ``__file__`` of every module under test. A base-RED receipt
without that line is INVALID.

DETERMINISM (binding): the fixtures are hermetic in-memory SQLite
(``StaticPool``), the rows are BACKDATED (never a wall-clock read, never a
sleep), the mode ladder is controlled by patching the name the module
actually calls, and NO test touches the network, the live DB or the real
clock.

LANE MARKER: the daemon-side hunks of this lane carry
``# liveness-instrument-truth lane — P2-<n>: ...`` (this file is P2-9c).
"""

from __future__ import annotations

import asyncio
import ast
import inspect
import logging
import re
import subprocess
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session

# ── COLLECTION-TIME IMPORT PROVENANCE (base-leg rule — see the module
#    docstring). The ``daemon`` PACKAGE is resolved and asserted BEFORE
#    any ``daemon.services.*`` import, so a wrong-tree import fails
#    collection instead of faking a base leg.
_REPO_ROOT = Path(__file__).resolve().parents[3]

import daemon as _daemon  # noqa: E402

assert Path(_daemon.__file__).resolve().is_relative_to(_REPO_ROOT), (
    f"wrong-tree import: daemon={_daemon.__file__} is not under {_REPO_ROOT}"
)

import daemon.services.child_reports as _cr  # noqa: E402

assert Path(_cr.__file__).resolve().is_relative_to(_REPO_ROOT), (
    f"wrong-tree import: {_cr.__file__} is not under {_REPO_ROOT}"
)

import daemon.services.report_delivery_recovery as _rdr  # noqa: E402

assert Path(_rdr.__file__).resolve().is_relative_to(_REPO_ROOT), (
    f"wrong-tree import: {_rdr.__file__} is not under {_REPO_ROOT}"
)

import daemon.services.waiting_children_watchdog as _wcw  # noqa: E402

assert Path(_wcw.__file__).resolve().is_relative_to(_REPO_ROOT), (
    f"wrong-tree import: {_wcw.__file__} is not under {_REPO_ROOT}"
)

print(
    f"IMPORT_PROVENANCE child_reports={_cr.__file__} repo_root={_REPO_ROOT}"
)
print(
    f"IMPORT_PROVENANCE report_delivery_recovery={_rdr.__file__} "
    f"repo_root={_REPO_ROOT}"
)
print(
    f"IMPORT_PROVENANCE waiting_children_watchdog={_wcw.__file__} "
    f"repo_root={_REPO_ROOT}"
)
print(f"IMPORT_PROVENANCE daemon_package={_daemon.__file__} repo_root={_REPO_ROOT}")

# The mission-record MODELS + the SERVICE exist at base AND at HEAD (only
# P1's read SYMBOLS are HEAD-only) — these imports are safe at module scope.
from daemon.repositories.mission_record.models import (  # noqa: E402
    CommissionState,
    MissionCommission,
    MissionRecord,
    MissionStatus,
)
from daemon.repositories.mission_record.repository import (  # noqa: E402
    MissionRecordRepository,
)
from daemon.services.mission_record_service import (  # noqa: E402
    MissionRecordService,
)

# ── Constants (fixed ids — the assertions never depend on randomness) ────

ANCHOR = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
ANCHOR_B = "dddddddd-4444-4444-8444-dddddddddddd"
WORKER = "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb"
COMMISSIONER = "cccccccc-3333-4333-8333-cccccccccccc"
MISSION_ID = "mission-parity-1"
MISSION_ID_B = "mission-parity-2"

#: Backdated stamps — the rows never depend on the wall clock.
EPOCH_CREATED = "2026-01-01T00:00:00Z"
COMMISSION_CREATED = "2026-01-01T00:05:00Z"

#: The base sha (plan-overview §10) and the F-REVIVE range (plan-overview
#: §13.1) the FC-6 disjointness proof is measured against.
BASE_SHA = "3b71dd0c3"
FREVIVE_BASE = "5cc5912f7"
#: Liveness-instrument-truth lane tip (the P2 hunk lands here; the merged
#: tree additionally carries the husk Seam B hunk at 38808b105/v0.31.67).
LIVENESS_SHA = "df962f7c9"

#: The gate's owned band + its single caller (phase2-plan P2-6 / P2-6b).
GATE_BAND = (3395, 3435)
GATE_CALLER_LINES = (3555, 3559)


# ── Small helpers ─────────────────────────────────────────────────────────


def _force_enforce(monkeypatch) -> None:
    """Arm the mode ladder for the module under test.

    The ladder's owner is ``mission_record_service``; ``mission_record_reads``
    IMPORTS the helper, so the name the module actually CALLS is the module
    global ``mission_record_reads.mission_records_enforce_enabled`` — that
    is the seam patched here (the ladder itself is never re-implemented).
    """
    import daemon.services.mission_record_reads as _mrr

    monkeypatch.setattr(_mrr, "mission_records_enforce_enabled", lambda: True)


def _force_inactive(monkeypatch) -> None:
    """Disarm the mode ladder (the ladder is OFF, not UNKNOWN)."""
    import daemon.services.mission_record_reads as _mrr

    monkeypatch.setattr(_mrr, "mission_records_enforce_enabled", lambda: False)


def _counter(out, name: str) -> int:
    """A lane counter's value — TOLERANT of the base tree.

    The re-evaluation counters are HEAD-only symbols: on the base tree the
    attribute does not exist, and a missing attribute must surface as a
    behavioural RED (an assertion failure), NEVER as an ``AttributeError``
    crash. ``getattr`` with a ``0`` default turns "the counter is absent"
    into "the counter is zero" — which is exactly what the base tree's
    behaviour is (no hook ⇒ no re-evaluation ⇒ nothing counted).
    """
    return int(getattr(out, name, 0))


def _hook_exists(service) -> bool:
    """Does this service carry the re-evaluation hook? (HEAD-only symbol.)"""
    return hasattr(service, "_re_evaluate_mission_anchor")


def _definition_sites(tree_root: Path, symbol_name: str) -> list[str]:
    """Every ``daemon/`` source file that DEFINES ``symbol_name`` (AST,
    not grep — a mere call never counts)."""
    hits: list[str] = []
    for path in sorted((tree_root / "daemon").rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError):  # pragma: no cover — defensive
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == symbol_name
            ):
                hits.append(str(path.relative_to(tree_root)))
                break
    return hits


# ── The mission ledger (hermetic in-memory SQLite) ───────────────────────


def _mission_engine():
    """A hermetic in-memory SQLite engine carrying ONLY the two
    mission-record tables (``SQLModel.metadata.create_all`` scoped to the
    mission tables)."""
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(
        eng,
        tables=[MissionRecord.__table__, MissionCommission.__table__],
    )
    return eng


def _seed_epoch(
    engine,
    *,
    mission_id: str = MISSION_ID,
    anchor: str = ANCHOR,
    status: str = MissionStatus.OPEN.value,
) -> None:
    with Session(engine) as session:
        session.add(
            MissionRecord(
                mission_id=mission_id,
                anchor_instance_id=anchor,
                epoch_seq=1,
                founding_source="user_api",
                status=status,
                created_at=EPOCH_CREATED,
            )
        )
        session.commit()


def _seed_commission(
    engine,
    *,
    mission_id: str = MISSION_ID,
    commissioner: str = COMMISSIONER,
    worker: str = WORKER,
    state: str = CommissionState.OUTSTANDING.value,
    advisory: bool = False,
) -> str:
    """Insert one commission row; return its id."""
    commission_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(
            MissionCommission(
                commission_id=commission_id,
                mission_id=mission_id,
                commissioner_instance_id=commissioner,
                worker_instance_id=worker,
                lane="send_message",
                state=state,
                advisory_backfill=advisory,
                created_at=COMMISSION_CREATED,
            )
        )
        session.commit()
    return commission_id


def _load_commission(engine, commission_id: str) -> MissionCommission:
    with Session(engine) as session:
        return session.get(MissionCommission, commission_id)


# ── The gate fixture (F2-H) ───────────────────────────────────────────────


class _GateManager:
    """The manager double for the root-completion gate.

    ``count_outstanding_commissions`` models the LEGACY facade the gate
    used before P2-6 (in production it is MODE-AWARE: it returns ``0``
    when the ladder is not enforcing). The double is wired so the base
    leg and the head leg see the SAME answer — the F2-H pins are control
    rows (GREEN at base) and their non-vacuity is proven by mutation.
    """

    def __init__(self, engine, *, count_outstanding_commissions: int = 0):
        self._engine = engine
        self._instance_repository = SimpleNamespace(engine=engine)
        self.count_outstanding_commissions = (
            lambda instance_id: count_outstanding_commissions
        )
        self.count_outstanding_report_obligations = lambda instance_id: 0


class _GateSession:
    """A session double for the gate's ``pending_count`` read (0 rows)."""

    def exec(self, *args, **kwargs):
        return SimpleNamespace(scalar_one=lambda: 0)


def _build_gate(engine, *, count_outstanding_commissions: int = 0):
    """Build the gate service with every NON-mission leg neutralised.

    Only the mission leg is under test here; the bus leg is driven
    through its REAL helper (the fail-open envelope is the claim), the
    tree-liveness leg is stubbed to "not live", and the wedge resolver
    (the gate's final leg) is stubbed to "allow".
    """
    manager = _GateManager(
        engine,
        count_outstanding_commissions=count_outstanding_commissions,
    )
    service = _cr.ChildReportsService(manager=manager)

    async def _wedge_resolver(session, instance_id):
        return True, None, False

    service._gate_wedge_resolver = _wedge_resolver
    return service, manager


@pytest.fixture
def tree_liveness_stub(monkeypatch):
    """Neutralise the gate's tree-liveness leg (the claim under test in
    F2-H is the mission leg; the member-probe-error HOLD is pinned
    separately against the REAL guard leg)."""
    import daemon.services.mission_live_guard as _mlg

    async def _evaluate(**kwargs):
        return SimpleNamespace(
            live=False,
            reason="all-terminal",
            error=False,
            timed_out=False,
        )

    monkeypatch.setattr(_mlg, "evaluate_mission_live", _evaluate)
    return _evaluate


# ── The re-evaluation harness (F2-G) ──────────────────────────────────────


class _RecordingManager:
    """The manager double for the re-evaluation hook.

    ``enqueue_message`` is the WAKE-ONLY primitive (the same seam the
    manual ping uses). It RECORDS the call — the pin asserts the target,
    the source and the metadata.
    """

    def __init__(self, engine, loop, wakes):
        self._engine = engine
        self._loop = loop
        self.wakes = wakes

    async def enqueue_message(
        self,
        instance_id,
        message,
        source="api",
        priority=1,
        metadata=None,
        **kwargs,
    ):
        self.wakes.append(
            {
                "instance_id": instance_id,
                "message": message,
                "source": source,
                "priority": priority,
                "metadata": metadata,
            }
        )
        return SimpleNamespace(message_id="wake-1")


class _BusyTaskRepo:
    """The task repository double — ``has_instance_busy`` only."""

    def __init__(self, busy_ids=()):
        self.busy_ids = set(busy_ids)
        self.calls: list[str] = []

    def has_instance_busy(self, instance_id: str) -> bool:
        self.calls.append(instance_id)
        return instance_id in self.busy_ids


class _InstanceRepo:
    """The instance repository double — ``get`` only (the anchor row)."""

    def __init__(self, statuses: dict[str, str]):
        self.statuses = dict(statuses)
        self.calls: list[str] = []

    def get(self, instance_id: str):
        self.calls.append(instance_id)
        status = self.statuses.get(instance_id)
        if status is None:
            return None
        return SimpleNamespace(instance_id=instance_id, status=status)


def _build_rdr(
    engine,
    *,
    loop,
    wakes,
    anchor_status: str = "waiting_children",
    statuses: dict[str, str] | None = None,
    busy_ids=(),
    wake_enabled: bool = True,
    task_repo=None,
):
    """Build the sweep service with the hook's seams wired.

    The ``wake_mission_settled_root`` lever is HEAD-only: on the base tree
    the constructor does not accept it, so it is passed ONLY when the
    signature carries it (the base leg then exercises the base service —
    which has no hook at all).
    """
    manager = _RecordingManager(engine, loop, wakes)
    kwargs = {}
    if (
        "wake_mission_settled_root"
        in inspect.signature(_rdr.ReportDeliveryRecoveryService.__init__).parameters
    ):
        kwargs["wake_mission_settled_root"] = wake_enabled
    service = _rdr.ReportDeliveryRecoveryService(
        task_repo=task_repo if task_repo is not None else _BusyTaskRepo(busy_ids),
        report_injection_repo=SimpleNamespace(),
        queue_repo=SimpleNamespace(),
        instance_repo=_InstanceRepo(
            statuses if statuses is not None else {ANCHOR: anchor_status}
        ),
        manager_ref=manager,
        interval_seconds=300,
        age_bound_minutes=10,
        batch_cap=50,
        lane_deferred=False,
        lane_no_row_backstop=False,
        lane_pending_age=False,
        lane_recovery_retry=False,
        lane_orphan=False,
        lane_stuck_wake=False,
        lane_mission_reconciliation=True,
        mission_record_repo=MissionRecordRepository(engine),
        mission_record_service=MissionRecordService(engine),
        **kwargs,
    )
    return service, manager


@pytest.fixture
def manager_loop():
    """A REAL event loop on a background thread.

    The wake is bridged onto the manager's loop
    (``asyncio.run_coroutine_threadsafe(...).result(8.0)``) — the test
    drives the REAL bridge, not a stub.
    """
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    yield loop
    loop.call_soon_threadsafe(loop.stop)
    thread.join(timeout=5)
    loop.close()


def _retire(engine, service, commission_id: str, *, mode: str = "enforce"):
    """Retire ONE commission through the guarded abandon path.

    The guarded transition (``rowcount == 1``) is the durable exactly-once
    key (LS-1): the hook fires on that edge only.
    """
    out = _rdr.MissionReconciliationLaneResult()
    commission = _load_commission(engine, commission_id)
    service._abandon_commission(
        commission,
        out,
        mode=mode,
        reason="ttl_expired_not_live",
        age_seconds=99_999,
    )
    return out


# ── FC-6 — the git-level helpers ─────────────────────────────────────────


_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(_REPO_ROOT), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _diff_hunks(*args: str, unified: int | None = None) -> list[tuple[int, int, int, int]]:
    """The ``@@`` headers of a git diff — ``(old_start, old_count,
    new_start, new_count)``.

    ``unified=None`` (the default) is git's DEFAULT context — the view the
    lane's disjointness proof uses ("exactly one hunk"). ``unified=0`` is
    the precise-range view the landed-range proof uses.
    """
    cmd = ["git", "-C", str(_REPO_ROOT), "diff"]
    if unified is not None:
        cmd.append(f"--unified={unified}")
    cmd.extend(args)
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    hunks = []
    for line in out.splitlines():
        if not line.startswith("@@"):
            continue
        match = _HUNK_RE.match(line)
        if match is None:
            continue
        old_start = int(match.group(1))
        old_count = int(match.group(2) or 1)
        new_start = int(match.group(3))
        new_count = int(match.group(4) or 1)
        hunks.append((old_start, old_count, new_start, new_count))
    return hunks


# ═════════════════════════════════════════════════════════════════════════
# F2-H — the gate's polarity (control rows — GREEN at base)
# ═════════════════════════════════════════════════════════════════════════


async def test_pin_f2h_01_the_gate_polarity_is_unchanged(
    monkeypatch, tree_liveness_stub
):
    """PIN-F2H-01 — the gate's POLARITY is unchanged (F-CORE).

    Three claims, one pin:

    * the ``MISSION_READ_UNKNOWN`` sentinel (``-1``) still means
      **PROCEED** — the mission leg never HOLDS the publish on an unknown
      count (the fail-open contract lives in the helper);
    * the bus leg still fails OPEN (a missing / failing bus singleton
      counts 0 — the gate's own fail-open envelope);
    * the member-probe-error leg still HOLDS (the tree is held — a probe
      that cannot prove the tree stale must not release it).

    CONTROL ROW: GREEN at base (the base gate's mission reader is the
    mode-aware manager facade, which answers ``-1`` the same way). Its
    non-vacuity is proven by the MUTATION leg (make the gate hold on
    ``-1`` ⇒ RED).
    """
    _force_enforce(monkeypatch)
    # The engine carries NO mission tables ⇒ the shared primitive's read
    # FAULTS ⇒ the obligation is UNKNOWN (``-1``).
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    service, _manager = _build_gate(engine, count_outstanding_commissions=-1)

    # The fixture must REALLY produce the UNKNOWN sentinel — otherwise the
    # pin would be vacuous (the leg would simply read "0 outstanding").
    assert service._count_outstanding_mission_commissions(ANCHOR) == -1, (
        "the fixture must put the mission leg on the UNKNOWN sentinel "
        "(-1) — the gate's fail-open path is what is under test"
    )

    allowed, reason, declared_wait = await service._root_completion_gate(
        _GateSession(), ANCHOR
    )

    assert allowed is True, (
        "an UNKNOWN mission count must NOT hold the publish (fail-open) — "
        f"the gate returned allowed={allowed} reason={reason!r}"
    )
    assert reason is None or "mission_commissions" not in str(reason), (
        f"the mission leg must not block on an unknown count; reason={reason!r}"
    )

    # ── the bus leg fails OPEN ───────────────────────────────────────
    import daemon.services.dependency_bus as _dep_bus

    class _RaisingBus:
        def count_fulfillable_pending_for_target_sync(self, instance_id):
            raise RuntimeError("bus singleton fault")

    monkeypatch.setattr(_dep_bus, "get_dependency_bus", lambda: _RaisingBus())
    assert service._bus_count_fulfillable_pending_for_target_sync(ANCHOR) == 0, (
        "the bus leg must fail OPEN — a bus fault counts 0, never a hold"
    )

    # ── the member-probe-error leg HOLDS ─────────────────────────────
    from daemon.services.mission_live_guard import (
        _member_alive_companion_verdict,
    )

    class _FaultingMemberRepo:
        def has_live_work(self, instance_id):
            raise RuntimeError("member probe fault")

    verdict = await _member_alive_companion_verdict(
        instance_repository=_FaultingMemberRepo(),
        instance_id=ANCHOR,
        member_status={ANCHOR: "waiting_children", WORKER: "running"},
        stranded_excluded=[],
        timeout_seconds=3600,
    )
    assert verdict.live is True, (
        "a member-probe fault must HOLD the tree (fail-miss) — the leg "
        f"cannot prove the tree stale; verdict={verdict!r}"
    )
    assert verdict.error is True, (
        f"the member-probe fault must be VISIBLE (error=True); got {verdict!r}"
    )


async def test_pin_f2h_02_the_mode_ladder_is_inherited_not_reapplied(
    monkeypatch, tree_liveness_stub
):
    """PIN-F2H-02 — the mode ladder is INHERITED, never re-applied.

    With the ladder INACTIVE (``dry``/``off``) the shared primitive
    returns a REAL ``False`` (the feature is OFF, not UNKNOWN) ⇒ the
    gate's mission leg does NOT block — the same behaviour the base
    gate had through the mode-aware manager facade (R-2).

    CONTROL ROW: GREEN at base (the base facade is mode-aware too). Its
    non-vacuity is proven by the MUTATION leg (drop the mode gate inside
    the primitive ⇒ the dry fixture reads the real count ⇒ the gate
    blocks ⇒ RED).
    """
    _force_inactive(monkeypatch)
    engine = _mission_engine()
    # A REAL outstanding commission: with the mode gate honoured the
    # count is 0 (the ladder is OFF); with the mode gate DROPPED the
    # count is 1 ⇒ the gate would block.
    _seed_epoch(engine)
    _seed_commission(engine)
    service, _manager = _build_gate(engine, count_outstanding_commissions=0)

    allowed, reason, _declared = await service._root_completion_gate(
        _GateSession(), ANCHOR
    )

    assert allowed is True, (
        "with the ladder INACTIVE the gate must proceed (the feature is "
        f"OFF, not unknown) — allowed={allowed} reason={reason!r}"
    )
    assert reason is None or "mission_commissions" not in str(reason), (
        f"the inactive ladder must not arm the mission leg; reason={reason!r}"
    )


# ═════════════════════════════════════════════════════════════════════════
# FC-6 — the diff shape + the F-REVIVE disjointness proof
# ═════════════════════════════════════════════════════════════════════════


def test_pin_fc6_01_the_gate_diff_is_one_hunk_inside_the_band():
    """PIN-FC6-01 — P2's ``child_reports.py`` diff is ONE hunk inside the
    ``:3395-3435`` band, the caller at ``:3555-3559`` is byte-identical to
    the committed base, and the band intersects NO landed F-REVIVE hunk.

    STATIC pin (no mutation leg — it pins a DIFF, not a runtime
    behaviour). The base leg is RED because the base tree carries NO P2
    change at all (the diff is empty ⇒ "exactly one hunk" fails).
    """
    band_lo, band_hi = GATE_BAND
    path = "daemon/services/child_reports.py"

    # ── (a) P2's own diff: exactly ONE hunk, inside the band ───────
    # Scoped to the liveness lane range (BASE_SHA..LIVENESS_SHA): the
    # merged tree also carries the husk Seam B hunk (38808b105/v0.31.67)
    # in the same file, so a working-tree diff would show 2 hunks.
    hunks = _diff_hunks(f"{BASE_SHA}..{LIVENESS_SHA}", "--", path)
    assert len(hunks) == 1, (
        f"P2's {path} diff must be EXACTLY ONE hunk inside the "
        f"[{band_lo}, {band_hi}] band; found {len(hunks)}: {hunks}"
    )
    old_start, old_count, new_start, new_count = hunks[0]
    assert band_lo <= old_start and old_start + old_count - 1 <= band_hi, (
        f"the hunk's OLD range [{old_start}, {old_start + old_count - 1}] "
        f"escapes the band [{band_lo}, {band_hi}]"
    )
    assert band_lo <= new_start and new_start + new_count - 1 <= band_hi, (
        f"the hunk's NEW range [{new_start}, {new_start + new_count - 1}] "
        f"escapes the band [{band_lo}, {band_hi}]"
    )

    # ── (b) the single caller is byte-identical to the committed base ─
    first, last = GATE_CALLER_LINES
    base_lines = _git(
        "show", f"{BASE_SHA}:{path}"
    ).splitlines()[first - 1 : last]
    work_lines = (_REPO_ROOT / path).read_text(encoding="utf-8").splitlines()[
        first - 1 : last
    ]
    assert base_lines == work_lines, (
        f"the gate's single caller (:{first}-{last}) must stay "
        f"BYTE-IDENTICAL; base={base_lines!r} work={work_lines!r}"
    )

    # ── (c) the band intersects NO landed F-REVIVE hunk ─────────────
    landed = _diff_hunks(FREVIVE_BASE, BASE_SHA, "--", path, unified=0)
    assert landed, "the F-REVIVE range must carry hunks (the proof needs them)"
    for old_start, old_count, new_start, new_count in landed:
        new_lo, new_hi = new_start, new_start + new_count - 1
        assert new_hi < band_lo or new_lo > band_hi, (
            f"a landed F-REVIVE hunk [{new_lo}, {new_hi}] intersects the "
            f"P2 band [{band_lo}, {band_hi}] — the edits are NOT disjoint"
        )


# ═════════════════════════════════════════════════════════════════════════
# F2-G — the mission→instance re-evaluation hook
# ═════════════════════════════════════════════════════════════════════════


def test_pin_f2g_01_the_re_evaluation_fires_exactly_once(
    monkeypatch, manager_loop
):
    """PIN-F2G-01 — the re-evaluation fires EXACTLY once.

    Retiring the last outstanding commission of a parked
    (``waiting_children``) anchor wakes that anchor exactly once, with
    ``source == "system:mission-settled"`` and
    ``metadata["mission_settled"] is True``.

    Base-RED: the base tree has NO hook ⇒ zero wakes ⇒ the wake
    assertion fails (a behavioural RED, not a crash).
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    commission_id = _seed_commission(engine)
    wakes: list[dict] = []
    service, _manager = _build_rdr(engine, loop=manager_loop, wakes=wakes)

    out = _retire(engine, service, commission_id)

    assert len(wakes) == 1, (
        "retiring the LAST outstanding commission of a parked anchor must "
        f"wake it EXACTLY once; got {len(wakes)} wake(s): {wakes!r}"
    )
    wake = wakes[0]
    assert wake["instance_id"] == ANCHOR, (
        f"the wake must target the ANCHOR; got {wake['instance_id']!r}"
    )
    assert wake["source"] == "system:mission-settled", (
        f"the wake's source must be the dedicated family; got {wake['source']!r}"
    )
    assert wake["priority"] == 1, (
        f"the wake must be a priority-1 sentinel; got {wake['priority']!r}"
    )
    metadata = wake["metadata"] or {}
    assert metadata.get("mission_settled") is True, (
        f"the wake's metadata must carry mission_settled=True; got {metadata!r}"
    )
    assert metadata.get("commission_id") == commission_id, (
        f"the wake's metadata must carry the retired commission id; got {metadata!r}"
    )
    assert _counter(out, "mission_settled_reevaluations") == 1, (
        "the re-evaluation must be VISIBLE in the lane counters"
    )


def test_pin_f2g_02_no_re_evaluation_while_another_commission_is_outstanding(
    monkeypatch, manager_loop
):
    """PIN-F2G-02 — NO re-evaluation while another commission is
    outstanding (the anchor is NOT settled).

    CONTROL ROW: GREEN at base (the base tree has no hook at all ⇒ no
    re-evaluation either). Non-vacuity is proven by the MUTATION leg
    (drop the "settled" condition ⇒ RED).
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    retired = _seed_commission(engine)
    _seed_commission(engine)  # a SECOND outstanding commission
    wakes: list[dict] = []
    service, _manager = _build_rdr(engine, loop=manager_loop, wakes=wakes)

    out = _retire(engine, service, retired)

    assert wakes == [], (
        "the anchor still owes an outstanding commission — it is NOT "
        f"settled, so NO wake may fire; got {wakes!r}"
    )
    assert _counter(out, "mission_settled_reevaluations") == 0, (
        "no re-evaluation may be counted while the anchor is unsettled"
    )


def test_pin_f2g_03_no_re_evaluation_when_the_anchor_is_not_parked(
    monkeypatch, manager_loop
):
    """PIN-F2G-03 — NO re-evaluation when the anchor is NOT parked (it is
    not ``waiting_children``).

    CONTROL ROW: GREEN at base (the base tree has no hook at all). The
    claim is a regression guard: the hook must wake a PARKED anchor only.
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    commission_id = _seed_commission(engine)
    wakes: list[dict] = []
    service, _manager = _build_rdr(
        engine,
        loop=manager_loop,
        wakes=wakes,
        anchor_status="running",
    )

    out = _retire(engine, service, commission_id)

    assert wakes == [], (
        "the anchor is RUNNING (not parked) — no wake may fire; got "
        f"{wakes!r}"
    )
    assert _counter(out, "mission_settled_reevaluations") == 0, (
        "no re-evaluation may be counted for an unparked anchor"
    )


def test_pin_f2g_04_no_second_re_evaluation_on_a_repeated_sweep(
    monkeypatch, manager_loop
):
    """PIN-F2G-04 — NO second re-evaluation on a repeated sweep.

    Two sweep passes over the same retired row ⇒ exactly ONE wake in
    total (the row is no longer ``outstanding``, so the second pass
    never reaches the guarded transition's True edge — LS-1).

    Base-RED: the base tree has NO hook ⇒ zero wakes ⇒ the assertion
    fails.
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    commission_id = _seed_commission(engine)
    wakes: list[dict] = []
    service, _manager = _build_rdr(engine, loop=manager_loop, wakes=wakes)

    _retire(engine, service, commission_id)
    second = _retire(engine, service, commission_id)

    assert len(wakes) == 1, (
        "the re-evaluation must fire EXACTLY once across repeated sweeps; "
        f"got {len(wakes)} wake(s): {wakes!r}"
    )
    assert _counter(second, "already_resolved") == 1, (
        "the second pass must see the guarded transition's rowcount==0 "
        "(already_resolved) — never a retry in place"
    )


def test_pin_f2g_05_no_re_evaluation_when_the_predicate_is_unknown(
    monkeypatch, manager_loop
):
    """PIN-F2G-05 — NO re-evaluation when the shared predicate is UNKNOWN.

    A read fault makes the obligation UNKNOWN (``unsettled is None``) ⇒
    an unknown is NEVER "settled" ⇒ no wake.

    CONTROL ROW: GREEN at base (the base tree has no hook at all).
    Non-vacuity is proven by the MUTATION leg (treat ``None`` as settled
    ⇒ RED).
    """
    import daemon.services.mission_record_reads as _mrr

    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    commission_id = _seed_commission(engine)
    # The obligation READ faults ⇒ the predicate is UNKNOWN.
    monkeypatch.setattr(
        _mrr, "count_outstanding_commissions", lambda engine, anchor: -1
    )
    wakes: list[dict] = []
    service, _manager = _build_rdr(engine, loop=manager_loop, wakes=wakes)

    out = _retire(engine, service, commission_id)

    assert wakes == [], (
        "an UNKNOWN obligation is never 'settled' — no wake may fire; got "
        f"{wakes!r}"
    )
    assert _counter(out, "mission_settled_reevaluations") == 0, (
        "no re-evaluation may be counted for an UNKNOWN obligation"
    )


def test_pin_f2g_06_the_hook_is_enforce_only(monkeypatch, manager_loop):
    """PIN-F2G-06 (LS-3) — the hook is ENFORCE-ONLY.

    With the ladder in ``dry`` the guarded transition does not fire and
    NO wake may be enqueued; the skip is counted so the operator can see
    that the dry preview would not have woken the anchor.

    CONTROL ROW: GREEN at base (the base tree has no hook at all).
    Non-vacuity is proven by the MUTATION leg (move the hook OUTSIDE the
    ``if enforcing:`` blocks ⇒ the dry fixture fires a wake ⇒ RED).
    """
    _force_inactive(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    commission_id = _seed_commission(engine)
    wakes: list[dict] = []
    service, _manager = _build_rdr(engine, loop=manager_loop, wakes=wakes)

    out = _retire(engine, service, commission_id, mode="dry")

    assert wakes == [], (
        "the dry ladder must never wake the anchor (LS-3 — ENFORCE-ONLY); "
        f"got {wakes!r}"
    )
    assert _counter(out, "mission_settled_reevaluations") == 0, (
        "no re-evaluation may be counted in dry mode"
    )
    # The skip counter is a HEAD-only symbol: on the base tree the
    # attribute does not exist, so the assertion is skipped there (the
    # base leg is a CONTROL row — GREEN by design).
    skips = getattr(out, "mission_settled_reevaluation_skips", None)
    if skips is not None:
        assert skips == 1, (
            "the dry ladder's skip must be COUNTED (the hook is never "
            f"invisible); got {skips}"
        )


def test_pin_f2g_07_the_in_memory_guard_is_per_anchor(monkeypatch, manager_loop):
    """PIN-F2G-07 (LS-2) — the in-memory guard is PER-ANCHOR.

    A retirement for anchor A must NEVER suppress a retirement for
    anchor B (a global guard would silently drop B's wake).

    CONTROL ROW: GREEN at base (the base tree has no hook at all ⇒ both
    anchors are silent ⇒ the comparison holds). Non-vacuity is proven by
    the MUTATION leg (make the guard global ⇒ anchor B's wake is
    dropped ⇒ RED).
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine, mission_id=MISSION_ID, anchor=ANCHOR)
    _seed_epoch(engine, mission_id=MISSION_ID_B, anchor=ANCHOR_B)
    commission_a = _seed_commission(engine, mission_id=MISSION_ID)
    commission_b = _seed_commission(engine, mission_id=MISSION_ID_B)
    wakes: list[dict] = []
    service, _manager = _build_rdr(
        engine,
        loop=manager_loop,
        wakes=wakes,
        statuses={ANCHOR: "waiting_children", ANCHOR_B: "waiting_children"},
    )

    _retire(engine, service, commission_a)
    _retire(engine, service, commission_b)

    wakes_a = [w for w in wakes if w["instance_id"] == ANCHOR]
    wakes_b = [w for w in wakes if w["instance_id"] == ANCHOR_B]
    assert len(wakes_a) == len(wakes_b), (
        "the in-memory guard must be PER-ANCHOR — anchor A's retirement "
        f"must not suppress anchor B's wake (A={wakes_a!r} B={wakes_b!r})"
    )
    if _hook_exists(service):
        assert len(wakes_a) == 1 and len(wakes_b) == 1, (
            "head: each anchor must be woken exactly once "
            f"(A={len(wakes_a)} B={len(wakes_b)})"
        )
        assert wakes_a[0]["metadata"]["commission_id"] == commission_a
        assert wakes_b[0]["metadata"]["commission_id"] == commission_b


def test_pin_f2g_08_the_anchor_is_woken_never_the_commissioner(
    monkeypatch, manager_loop
):
    """PIN-F2G-08 (C-5) — the ANCHOR is woken, never the commissioner.

    The commissioner fallback is REMOVED: the wake target is the
    mission's ANCHOR (``read_mission_anchor_instance_id``), which in this
    fixture differs from the commissioner.

    Base-RED: the base tree has NO hook ⇒ the parked anchor is never
    woken ⇒ the assertion fails.
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine, anchor=ANCHOR)
    commission_id = _seed_commission(engine, commissioner=COMMISSIONER)
    wakes: list[dict] = []
    service, _manager = _build_rdr(engine, loop=manager_loop, wakes=wakes)

    _retire(engine, service, commission_id)

    assert len(wakes) == 1, (
        "the parked anchor must be woken exactly once; got "
        f"{len(wakes)} wake(s): {wakes!r}"
    )
    assert wakes[0]["instance_id"] == ANCHOR, (
        "the wake must target the ANCHOR — the commissioner fallback is "
        f"REMOVED; got {wakes[0]['instance_id']!r}"
    )
    assert wakes[0]["instance_id"] != COMMISSIONER, (
        "the wake must NEVER target the commissioner"
    )


def test_pin_f2g_09_an_unresolvable_anchor_is_skipped_and_counted(
    monkeypatch, manager_loop, caplog
):
    """PIN-F2G-09 (C-5) — an unresolvable anchor ⇒ NO re-evaluation, the
    skip is COUNTED, and the reason token is ``anchor_unresolved``.

    Base-RED: the base tree has neither the hook nor the skip counter
    ⇒ the assertion fails (behaviourally).
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    # NO epoch row ⇒ the mission's anchor cannot be resolved.
    commission_id = _seed_commission(engine)
    wakes: list[dict] = []
    service, _manager = _build_rdr(engine, loop=manager_loop, wakes=wakes)

    with caplog.at_level(logging.INFO, logger="daemon.services.report_delivery_recovery"):
        out = _retire(engine, service, commission_id)

    assert wakes == [], (
        "an unresolvable anchor must NOT be woken (and must never fall "
        f"back to the commissioner); got {wakes!r}"
    )
    assert _counter(out, "mission_settled_reevaluation_skips") == 1, (
        "the unresolvable-anchor skip must be COUNTED (the hook is never "
        "invisible)"
    )
    assert _counter(out, "mission_settled_reevaluations") == 0, (
        "no re-evaluation may be counted for an unresolvable anchor"
    )
    assert any(
        "anchor_unresolved" in record.getMessage() for record in caplog.records
    ), (
        "the skip's reason token must be 'anchor_unresolved' so the "
        "operator can tell WHY the anchor was not woken"
    )


def test_pin_f2g_10_the_lane6_header_names_both_sanctioned_callers():
    """PIN-F2G-10 (W-G) — the LANE-6 EXCEPTION header names BOTH
    sanctioned direct ``enqueue_message`` callers.

    ``_run_stuck_wake_lane`` (the wedge heal) AND
    ``_re_evaluate_mission_anchor`` (the mission-settled wake) call
    ``enqueue_message`` DIRECTLY from the sweep thread; the seam-(a)
    prohibition stays UNCHANGED for every other caller.

    Base-RED: the base header names only ONE caller ⇒ the assertion
    fails.
    """
    doc = _rdr.__doc__ or ""
    assert "LANE-6 EXCEPTION" in doc, (
        "the module docstring must carry the LANE-6 EXCEPTION header"
    )
    start = doc.index("LANE-6 EXCEPTION")
    end = doc.index("Service shape", start) if "Service shape" in doc[start:] else len(doc)
    header = doc[start:end]

    assert "_run_stuck_wake_lane" in header, (
        "the LANE-6 header must keep naming _run_stuck_wake_lane"
    )
    assert "_re_evaluate_mission_anchor" in header, (
        "the LANE-6 header must name _re_evaluate_mission_anchor too — "
        "there are TWO sanctioned direct enqueue_message callers"
    )
    assert "The ONE explicit exception" not in header, (
        "the header must no longer claim ONE exception — the "
        "mission-settled wake is the second sanctioned caller"
    )
    assert "seam-(a) blanket prohibition above is UNCHANGED" in header, (
        "the seam-(a) prohibition must stay UNCHANGED for every other "
        "caller"
    )


# ═════════════════════════════════════════════════════════════════════════
# WAVE 2 — F2-B (7 lockstep pins) / F2-C (6 parity rows) / S-3 (1)
#
# Every one of these pins drives BOTH readers on the SAME seeded state:
# the GATE via ``_root_completion_gate`` / ``_count_outstanding_mission_commissions``
# and the WATCHDOG via the SAME-NAMED probe ``_leg_unsettled_mission_commission``
# (or the wake-source dispatch site) — both names EXIST at base and head, so
# every base-RED is an ASSERTION about a verdict a base-era code path
# produced, never an AttributeError / TypeError / ImportError.
# ═════════════════════════════════════════════════════════════════════════

def _build_gate_real(engine, *, obligations: int = 0):
    """The gate with its mission leg on the REAL read path.

    ``manager._engine`` is a real hermetic engine (the gate's reader swap
    uses it); ``manager.count_outstanding_commissions`` is wired to the
    RAW count read so the BASE tree's facade delegation sees exactly the
    same ledger as the HEAD tree's shared primitive.
    """
    import daemon.services.mission_record_reads as _mrr

    manager = SimpleNamespace(
        _engine=engine,
        _instance_repository=SimpleNamespace(engine=engine),
        count_outstanding_commissions=lambda iid: _mrr.count_outstanding_commissions(
            engine, iid
        ),
        count_outstanding_report_obligations=lambda iid: obligations,
    )
    service = _cr.ChildReportsService(manager=manager)

    async def _wedge_resolver(session, instance_id):
        return True, None, False

    service._gate_wedge_resolver = _wedge_resolver
    return service, manager


def _build_watchdog(engine, *, tree_ids=(), task_repo=None):
    """The watchdog with a REAL mission service + a real engine.

    At base, Leg 5 runs the tree scan through
    ``_mission_record_service.commission_repository().find_outstanding_commission_for_worker``
    over ``_repo.get_tree_ids_permanent(parent_id)``; at head it reads the
    shared predicate through ``manager._engine``. Both paths are live in
    this one fixture.
    """
    from daemon.services.waiting_children_watchdog import (
        WaitingChildrenWatchdog,
    )

    repo = SimpleNamespace(
        get_tree_ids_permanent=lambda parent_id: list(tree_ids),
    )
    service = MissionRecordService(engine)
    manager = SimpleNamespace(
        _engine=engine,
        _mission_record_service=service,
        _task_repo=task_repo if task_repo is not None else SimpleNamespace(),
        _instance_repository=repo,
    )
    watchdog = WaitingChildrenWatchdog(
        repo,
        manager,
        task_repository=task_repo,
    )
    return watchdog, manager


_LEG5_UNSET = object()


def _neutralise_other_legs(watchdog, monkeypatch, *, leg5=_LEG5_UNSET):
    """Silence legs 1–4 so the wake-source verdict isolates Leg 5."""
    import daemon.services.mission_live_guard as _mlg

    watchdog._leg_live_delivery_task = lambda parent_id: False
    watchdog._leg_armed_job_watch = lambda parent_id: False
    watchdog._leg_open_report_obligation = lambda parent_id: False

    async def _quiet(**kwargs):
        return SimpleNamespace(
            live=False, reason="all-terminal", error=False, timed_out=False
        )

    monkeypatch.setattr(_mlg, "evaluate_mission_live", _quiet)
    # The watchdog binds the guard at MODULE level (:220) — patch its
    # own name too, not only the defining module.
    monkeypatch.setattr(_wcw, "evaluate_mission_live", _quiet)
    if leg5 is not _LEG5_UNSET:
        watchdog._leg_unsettled_mission_commission = lambda parent_id: leg5


async def _gate_verdict(service, *, obligations: int = 0):
    """Drive the gate with every non-under-test leg neutralised."""
    import daemon.services.dependency_bus as _dep_bus

    monkeypatch_bus = None  # the caller patches the bus when needed
    return await service._root_completion_gate(_GateSession(), ANCHOR)


# ── F2-B — the gate↔watchdog lockstep ────────────────────────────────────


def test_pin_f2b_01_advisory_free_outstanding_lockstep(monkeypatch):
    """PIN-F2B-01 — an advisory-FREE outstanding commission: the gate
    says "outstanding" and Leg 5 HOLDS (one authoritative fact).

    The commission is minted on a worker that is NOT in the watchdog's
    tree ⇒ at base the tree scan finds nothing while the gate's
    anchor-scoped count says 1 ⇒ DIVERGENT (a behavioural RED).
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    _seed_commission(engine, worker=WORKER, advisory=False)
    gate, _ = _build_gate_real(engine)
    watchdog, _ = _build_watchdog(engine, tree_ids=(ANCHOR,))  # worker NOT in tree

    count = gate._count_outstanding_mission_commissions(ANCHOR)
    leg5 = watchdog._leg_unsettled_mission_commission(ANCHOR)

    assert count == 1, f"the gate must read the advisory-free count; got {count}"
    assert leg5 is True, (
        "the gate (count=1) and Leg 5 must AGREE on an advisory-free "
        f"outstanding commission; got count={count} leg5={leg5!r}"
    )


def test_pin_f2b_02_advisory_only_lockstep(monkeypatch):
    """PIN-F2B-02 — an advisory-ONLY commission: BOTH readers say
    "not outstanding" (advisory rows are excluded from routing).

    At base the tree scan has NO advisory filter ⇒ Leg 5 HOLDS while
    the gate says 0 ⇒ DIVERGENT (a behavioural RED).
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    _seed_commission(engine, worker=ANCHOR, advisory=True)
    gate, _ = _build_gate_real(engine)
    watchdog, _ = _build_watchdog(engine, tree_ids=(ANCHOR,))

    count = gate._count_outstanding_mission_commissions(ANCHOR)
    leg5 = watchdog._leg_unsettled_mission_commission(ANCHOR)

    assert count == 0, f"the gate must exclude advisory rows; got {count}"
    assert leg5 is False, (
        "Leg 5 must agree with the gate on an advisory-only commission; "
        f"got count={count} leg5={leg5!r}"
    )


def test_pin_f2b_03_none_outstanding_is_the_control(monkeypatch):
    """PIN-F2B-03 — NO outstanding commission: both readers agree
    (the plan's CONTROL row — GREEN at base, declared)."""
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    gate, _ = _build_gate_real(engine)
    watchdog, _ = _build_watchdog(engine, tree_ids=(ANCHOR,))

    count = gate._count_outstanding_mission_commissions(ANCHOR)
    leg5 = watchdog._leg_unsettled_mission_commission(ANCHOR)

    assert count == 0 and leg5 is False, (
        f"both readers must say 'not outstanding'; got count={count} "
        f"leg5={leg5!r}"
    )


def test_pin_f2b_04_read_fault_is_unknown_in_both_readers(monkeypatch):
    """PIN-F2B-04 — a read fault: the gate's -1 means PROCEED and Leg 5
    is UNKNOWN (``None``) — comparable and equal, never "outstanding".

    At base the watchdog has NO shared read at all ⇒ its tree scan
    cannot report UNKNOWN ⇒ the pair is not comparable (RED).
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()  # tables exist, but the read is faulted below
    _seed_epoch(engine)
    _seed_commission(engine, worker=ANCHOR)
    import daemon.services.mission_record_reads as _mrr

    monkeypatch.setattr(
        _mrr, "count_outstanding_commissions", lambda _e, _a: -1
    )
    gate, _ = _build_gate_real(engine)
    watchdog, _ = _build_watchdog(engine, tree_ids=(ANCHOR,))

    count = gate._count_outstanding_mission_commissions(ANCHOR)
    leg5 = watchdog._leg_unsettled_mission_commission(ANCHOR)

    assert count == -1, f"the gate must surface MISSION_READ_UNKNOWN; got {count}"
    assert leg5 is None, (
        "Leg 5 must report UNKNOWN on the same fault — an unknown is "
        f"never 'settled' or 'outstanding'; got {leg5!r}"
    )


def test_pin_f2b_05_tree_to_anchor_coverage_delta(monkeypatch):
    """PIN-F2B-05 — the TREE→ANCHOR narrowing (overview R-4) is PINNED.

    A commission outstanding on a TREE MEMBER (not the anchor): at
    base the tree scan says "outstanding"; at head the anchor-scoped
    read says "not outstanding". The delta is exactly this row —
    documented and stable, never silently absorbed.
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine, anchor=ANCHOR)
    _seed_epoch(engine, mission_id=MISSION_ID_B, anchor=ANCHOR_B)
    _seed_commission(engine, mission_id=MISSION_ID_B, worker=WORKER)
    gate, _ = _build_gate_real(engine)
    watchdog, _ = _build_watchdog(engine, tree_ids=(ANCHOR, WORKER))

    count = gate._count_outstanding_mission_commissions(ANCHOR)
    leg5 = watchdog._leg_unsettled_mission_commission(ANCHOR)

    assert count == 0, (
        f"the anchor-scoped read must NOT see a tree member's commission; got {count}"
    )
    assert leg5 is False, (
        "the HEAD anchor-scoped read must NOT see the tree member's "
        f"commission; the base tree scan WOULD (the R-4 delta); got {leg5!r}"
    )


async def test_pin_f2b_06_the_mode_axis(monkeypatch, caplog):
    """PIN-F2B-06 (C-8 / DECISION 1, overview R-15) — with the ladder
    in ``dry`` Leg 5 does NOT hold (a REAL ``False``), the wake-source
    gate returns ``(False, None)`` so a wedge notice MAY fire, and the
    first inactive read emits ONE rate-limited WARNING while
    ``legs_mode_inactive_tick`` increments.

    At base Leg 5 is mode-BLIND and HOLDS on the outstanding commission
    ⇒ the wake-source gate returns ``(True, ...)`` ⇒ the notice is
    suppressed (a behavioural RED).
    """
    _force_inactive(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    _seed_commission(engine, worker=ANCHOR)
    watchdog, _ = _build_watchdog(engine, tree_ids=(ANCHOR,))
    _neutralise_other_legs(watchdog, monkeypatch)

    with caplog.at_level(logging.WARNING, logger="daemon.services.waiting_children_watchdog"):
        leg5 = watchdog._leg_unsettled_mission_commission(ANCHOR)
        verdict, leg = await watchdog._has_legitimate_wake_source(ANCHOR)
        # The rate-limited warning fires ONCE per process even across
        # a second read.
        watchdog._leg_unsettled_mission_commission(ANCHOR)

    assert leg5 is False, (
        "the inactive ladder must yield a REAL False (the leg does NOT "
        f"hold) — got {leg5!r}"
    )
    assert verdict is False, (
        "with Leg 5 not holding, the wake-source gate must NOT suppress "
        f"the wedge notice; got verdict={verdict!r} leg={leg!r}"
    )
    warnings = [
        r.getMessage() for r in caplog.records
        if "mode is inactive" in r.getMessage()
    ]
    assert len(warnings) == 1, (
        "the first inactive read must emit exactly ONE rate-limited "
        f"WARNING per process; got {len(warnings)}: {warnings!r}"
    )
    # The counter is a HEAD-only symbol — tolerate its absence at base
    # so the base leg remains a behavioural RED (the leg5/verdict
    # assertions above fail there), never an AttributeError.
    ticks = getattr(watchdog, "_legs_mode_inactive_tick", None)
    if ticks is not None:
        assert ticks == 3, (
            "every inactive read (direct, via the wake-source dispatch, "
            f"and the second direct read) must increment the tick; got {ticks}"
        )


async def test_pin_f2b_07_the_leg5_dispatch_site_is_tri_state(monkeypatch):
    """PIN-F2B-07 — the Leg 5 DISPATCH SITE maps ``None`` to UNKNOWN.

    With the predicate returning ``None`` the wake-source gate returns
    ``(None, None)`` ⇒ no notice and the episode is NOT closed. At
    base the bare ``if leg(...):`` reads ``None`` as FALSY ⇒ the gate
    returns ``(False, None)`` ⇒ a false notice fires (RED).
    """
    engine = _mission_engine()
    watchdog, _ = _build_watchdog(engine)
    _neutralise_other_legs(watchdog, monkeypatch, leg5=None)

    verdict, leg = await watchdog._has_legitimate_wake_source(ANCHOR)

    assert verdict is None, (
        "a None Leg 5 must map to UNKNOWN (no wedge notice on an "
        f"unknown) — got verdict={verdict!r} leg={leg!r}"
    )
    assert leg is None


# ── F2-C — the six §4.1 parity rows (one pin per gate leg, in map order) ──


def test_pin_f2c_01_bus_pending_parity(monkeypatch):
    """PIN-F2C-01 (§4.1 row 1) — the gate's BUS leg and the watchdog's
    Leg 4 bus leg agree: a pending watcher blocks the publish AND holds
    the wake source (no wedge notice).

    CONTROL ROW: GREEN at base (both legs predate this lane). The
    mutation (break the watchdog's bus leg) proves non-vacuity.
    """
    import daemon.services.dependency_bus as _dep_bus

    class _Bus:
        def count_fulfillable_pending_for_target_sync(self, instance_id):
            return 1

    monkeypatch.setattr(_dep_bus, "get_dependency_bus", lambda: _Bus())
    engine = _mission_engine()
    _seed_epoch(engine)
    gate, _ = _build_gate_real(engine)
    bus_count = gate._bus_count_fulfillable_pending_for_target_sync(ANCHOR)

    # Drive the WATCHDOG's Leg 4 through its own wake-source dispatch:
    # pass the SAME bus_pending_count the gate counted. Legs 1-3 and 5
    # are silenced; Leg 4 (the REAL guard) is the only hold source.
    watchdog, _ = _build_watchdog(engine)
    watchdog._leg_live_delivery_task = lambda parent_id: False
    watchdog._leg_armed_job_watch = lambda parent_id: False
    watchdog._leg_open_report_obligation = lambda parent_id: False
    watchdog._leg_unsettled_mission_commission = lambda parent_id: False
    verdict, leg = asyncio.run(
        watchdog._has_legitimate_wake_source(
        ANCHOR, bus_pending_count=bus_count
    )
    )

    assert bus_count == 1, f"the gate's bus leg must block; got {bus_count}"
    assert verdict is True and leg == watchdog._WAKE_LEG_RESUMABLE_DESCENDANT, (
        "the watchdog's Leg 4 bus leg must HOLD on the same pending "
        f"watcher (directional parity); got verdict={verdict!r} leg={leg!r}"
    )


async def test_pin_f2c_02_mission_parity(monkeypatch):
    """PIN-F2C-02 (§4.1 row 2) — the gate's MISSION leg and Leg 5 are
    ALIGNED BY CONSTRUCTION (one authoritative fact).

    Base-RED: the gate reads the anchor-scoped count while Leg 5 runs
    the advisory-inclusive tree scan ⇒ divergent.
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    # The worker is NOT in the watchdog tree: at base the tree scan
    # misses it while the gate counts it ⇒ divergent (RED).
    _seed_commission(engine, worker=WORKER)
    gate, _ = _build_gate_real(engine)
    watchdog, _ = _build_watchdog(engine, tree_ids=(ANCHOR,))
    _neutralise_other_legs(watchdog, monkeypatch)

    allowed, reason, _ = await gate._root_completion_gate(_GateSession(), ANCHOR)
    verdict, leg = await watchdog._has_legitimate_wake_source(ANCHOR)

    assert allowed is False and "mission_commissions=1" in (reason or ""), (
        f"the gate must block on the mission leg; allowed={allowed} reason={reason!r}"
    )
    assert verdict is True and leg == watchdog._WAKE_LEG_MISSION_COMMISSION, (
        "the watchdog's corresponding Leg 5 must HOLD on the same fact "
        f"(no wedge notice); got verdict={verdict!r} leg={leg!r}"
    )


async def test_pin_f2c_03_tree_liveness_parity(monkeypatch):
    """PIN-F2C-03 (§4.1 row 3) — the gate's TREE-LIVENESS leg and the
    watchdog's Leg 4 descendants agree on the same live verdict.

    CONTROL ROW: GREEN at base (both call the shared guard). Mutation
    (flip the gate's leg) proves non-vacuity.
    """
    import daemon.services.mission_live_guard as _mlg

    async def _live(**kwargs):
        return SimpleNamespace(
            live=True, reason="non-terminal member", error=False, timed_out=False
        )

    engine = _mission_engine()
    _seed_epoch(engine)
    gate, _ = _build_gate_real(engine)
    watchdog, _ = _build_watchdog(engine, tree_ids=(ANCHOR,))
    _neutralise_other_legs(watchdog, monkeypatch)
    # AFTER the neutraliser: both the gate (function-level import) and
    # the watchdog (module-level binding) must see the LIVE verdict.
    monkeypatch.setattr(_mlg, "evaluate_mission_live", _live)
    monkeypatch.setattr(_wcw, "evaluate_mission_live", _live)

    allowed, reason, _ = await gate._root_completion_gate(_GateSession(), ANCHOR)
    verdict, leg = await watchdog._has_legitimate_wake_source(ANCHOR)

    assert allowed is False and "tree_liveness" in (reason or ""), (
        f"the gate must block on tree-liveness; allowed={allowed} reason={reason!r}"
    )
    assert verdict is True and leg == watchdog._WAKE_LEG_RESUMABLE_DESCENDANT, (
        "the watchdog's Leg 4 must HOLD on the same live tree; got "
        f"verdict={verdict!r} leg={leg!r}"
    )


async def test_pin_f2c_04_pending_count_vs_leg1_is_approximate(monkeypatch):
    """PIN-F2C-04 (§4.1 row 4) — the gate's pending_count leg (a READY
    message) and the watchdog's Leg 1 (a PENDING task) both hold —
    APPROXIMATE parity (different row types and status sets).

    Base-RED: Leg 1's duck-typed probe is absent from the base task
    repository ⇒ it returns False ⇒ divergent ⇒ a notice fires.
    """
    from daemon.repositories.message_queue.models import MessageQueue
    from daemon.repositories.task.models import Task
    from daemon.repositories.task.repository import TaskRepository

    engine = _mission_engine()
    SQLModel.metadata.create_all(
        engine, tables=[MessageQueue.__table__, Task.__table__]
    )
    with Session(engine) as session:
        session.add(
            MessageQueue(
                message_id="ready-1", instance_id=ANCHOR, content="pending work"
            )
        )
        session.add(Task(instance_id=ANCHOR, status="pending"))
        session.commit()

    gate, _ = _build_gate_real(engine)
    watchdog, _ = _build_watchdog(
        engine, tree_ids=(ANCHOR,), task_repo=TaskRepository(engine)
    )
    _neutralise_other_legs(watchdog, monkeypatch)
    # Restore Leg 1 — it is the leg under test in this row.
    del watchdog._leg_live_delivery_task

    allowed, reason, _ = await gate._root_completion_gate(
        Session(engine), ANCHOR
    )
    leg1 = watchdog._leg_live_delivery_task(ANCHOR)

    assert allowed is False and "pending_count=1" in (reason or ""), (
        f"the gate must block on pending_count; allowed={allowed} reason={reason!r}"
    )
    assert leg1 is True, (
        "Leg 1 must hold on the live PENDING task (approximate parity); "
        f"got {leg1!r}"
    )


def test_pin_f2c_05_the_obligations_leg_residual_is_visible(monkeypatch):
    """PIN-F2C-05 (§4.1 row 5) — the gate's LEG 6 obligations leg has
    NO watchdog counterpart (named residual R-14). This pin asserts
    the residual is VISIBLE and NAMED, NEVER parity: a root parked
    only by outstanding report obligations may receive a benign
    wedge notice, and the wedge-notice counter makes it observable.

    CONTROL ROW: GREEN at base (the gate's obligations leg and the
    watchdog's lifetime counter both exist there).
    """
    engine = _mission_engine()
    _seed_epoch(engine)
    gate, _ = _build_gate_real(engine, obligations=1)
    watchdog, _ = _build_watchdog(engine)

    allowed, reason, _ = asyncio.run(
        gate._root_completion_gate(_GateSession(), ANCHOR)
    )
    counter = watchdog.wedge_notices_enqueued  # exists at base AND head

    assert allowed is False and "outstanding_report_obligations=1" in (reason or ""), (
        f"the gate must FAIL CLOSED on LEG 6; allowed={allowed} reason={reason!r}"
    )
    assert isinstance(counter, int), (
        f"the wedge-notice counter must make the benign notice visible; got {counter!r}"
    )
    # The residual is NAMED in this pin and in the §4.1 map it cites —
    # never claimed to be fixed.
    assert "R-14" in test_pin_f2c_05_the_obligations_leg_residual_is_visible.__doc__
    assert not hasattr(watchdog, "_leg_outstanding_report_obligations"), (
        "v1 must NOT add a sixth watchdog leg (R-14 stays a named residual)"
    )


def test_pin_f2c_06_the_freshness_row_claims_no_parity(monkeypatch):
    """PIN-F2C-06 (§4.1 row 6) — the freshness leg has no counterpart
    and no residual: the re-notice IS the remedy (the
    parent owes a response). This pin asserts the row makes NO
    parity claim.

    CONTROL ROW: GREEN at base (the gate's freshness leg and the
    watchdog's counter both exist there).
    """
    engine = _mission_engine()
    _seed_epoch(engine)
    gate, _ = _build_gate_real(engine)
    watchdog, _ = _build_watchdog(engine)

    allowed, reason, declared = asyncio.run(
        gate._root_completion_gate(_GateSession(), ANCHOR)
    )

    assert allowed is True and reason is None and declared is False, (
        "the freshness leg is routed through the wedge resolver; the "
        f"stub must allow; got allowed={allowed} reason={reason!r} declared={declared!r}"
    )
    assert not hasattr(watchdog, "_leg_freshness"), (
        "no watchdog freshness leg may be added in v1 — the re-notice "
        "is the remedy, not a parity leg"
    )
    assert "no counterpart" in test_pin_f2c_06_the_freshness_row_claims_no_parity.__doc__


# ── S-3 — one definition, two CONSUMERS, no forks ────────────────────────


def test_pin_s3_01_one_definition_two_consumers_no_fork():
    """PIN-S3-01 — the obligation fact has ONE definition and the
    gate + the watchdog Leg 5 are its two CONSUMERS; the tree scan is
    gone from the watchdog.

    Base-RED: the shared reader is NOT DEFINED (0 definitions) and the
    base watchdog still calls ``find_outstanding_commission_for_worker``
    ⇒ the assertions FAIL behaviourally (no import of a HEAD-only
    symbol at module scope).

    HONEST COUNT: ``read_mission_obligation`` has 3 LITERAL call sites
    (the gate helper, the adapter's internal call, the watchdog Leg 5's
    mode-axis read). S-3's "two call sites" means the two CONSUMERS
    (gate + watchdog); D2-10 adds the RDR hook as a THIRD consumer of
    the BOOLEAN ADAPTER, cited here rather than hidden.
    """
    readers = _definition_sites(_REPO_ROOT, "read_mission_obligation")
    predicates = _definition_sites(_REPO_ROOT, "anchor_has_unsettled_commission")
    print(f"S301 readers={readers} predicates={predicates}")

    assert len(readers) == 1, (
        f"the obligation fact must have exactly ONE reader definition; found {readers}"
    )
    assert len(predicates) == 1, (
        f"the obligation adapter must have exactly ONE definition; found {predicates}"
    )
    # TIGHTENED (wave-2 follow-up, G3): the watchdog coder removed the
    # legacy mock-engine tree-scan fallback, so the symbol must now be
    # absent from the WHOLE watchdog file — code AND comments.
    watchdog_src = (_REPO_ROOT / "daemon/services/waiting_children_watchdog.py").read_text(
        encoding="utf-8"
    )
    assert "find_outstanding_commission_for_worker" not in watchdog_src, (
        "the banned tree-scan reader must be absent from the WHOLE "
        "watchdog file (code and comments alike) — the fork it names is "
        "exactly what S-3 forbids"
    )


def test_pin_f2g_11_the_busy_check_fault_degrades_to_a_counted_skip(
    monkeypatch, manager_loop
):
    """PIN-F2G-11 (DISCLOSED ADDITION — the independent verifier's
    Phase-1 finding, G1) — a busy-check fault inside the hook degrades
    to "skip + count" (LS-5) and NEVER aborts the lane pass.

    ``has_instance_busy`` RAISES ⇒ the hook skips (no
    ``enqueue_message``), ``mission_settled_reevaluation_skips`` +1
    exactly once, and ``_abandon_commission`` completes normally (the
    abandonment is still counted; no exception escapes the call site).

    Base-RED: the base tree has no hook and no skip counter ⇒ the
    ``getattr``-style counter is 0 ⇒ the assertion FAILS
    (behaviourally — never an AttributeError).
    """
    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    commission_id = _seed_commission(engine)
    wakes: list[dict] = []

    class _FaultingTaskRepo(_BusyTaskRepo):
        def has_instance_busy(self, instance_id):
            self.calls.append(instance_id)
            raise RuntimeError("busy-check is down")

    task_repo = _FaultingTaskRepo()
    service, _manager = _build_rdr(
        engine, loop=manager_loop, wakes=wakes, task_repo=task_repo
    )

    escaped: list[BaseException] = []
    try:
        out = _retire(engine, service, commission_id)
    except BaseException as exc:  # noqa: BLE001 — the pin PROVES none escapes
        escaped.append(exc)
        out = _rdr.MissionReconciliationLaneResult()

    assert not escaped, (
        "a busy-check fault must NEVER escape the hook's call site (LS-5: "
        f"the designed 'skip + count' must not abort the lane pass); got "
        f"{type(escaped[0]).__name__}: {escaped[0]}"
    )
    assert wakes == [], (
        f"a faulting busy-check must NOT wake the anchor; got {wakes!r}"
    )
    assert _counter(out, "mission_settled_reevaluation_skips") == 1, (
        "the busy-check fault must be counted EXACTLY once as a skip "
        f"(a double count means the hook's own skip path faulted too); "
        f"got {getattr(out, 'mission_settled_reevaluation_skips', None)}"
    )
    assert out.recovered == 1, (
        "the lane pass must COMPLETE — the abandonment itself is "
        f"unaffected; got recovered={out.recovered}"
    )
    assert _counter(out, "mission_settled_reevaluations") == 0
    assert task_repo.calls, "the busy-check must actually have been consulted"


def test_pin_f2g_12_the_wake_requires_the_enforce_source_on_the_reread(
    monkeypatch, manager_loop
):
    """PIN-F2G-12 (D2-10 / LS-3 tightened — review N5) — the hook's
    re-read must carry ``source == "enforce"`` AND ``unsettled is
    False``.

    The call sites sit inside ``if enforcing:`` — the ladder state at
    the SWEEP BOUNDARY. The boolean adapter erases the mode axis: a
    ``source == "inactive"`` obligation (a mid-pass ladder flip; D2-1's
    REAL-False rule) reads as ``False`` == settled ⇒ a SPURIOUS wake.
    The hook must read ``read_mission_obligation`` DIRECTLY and require
    ``source == "enforce" and unsettled is False`` — suppressing on
    UNKNOWN (``PIN-F2G-05``) and on inactive; the LS-4 wedge notice
    stays the durable backstop for the suppressed case.

    RED at PRE-FIX head: the adapter reports "settled" for the inactive
    source ⇒ the wake FIRES (the spurious wake this pin forbids).
    CONTROL at base: no hook ⇒ no wake.
    """
    import daemon.services.mission_record_reads as _mrr

    _force_enforce(monkeypatch)
    engine = _mission_engine()
    _seed_epoch(engine)
    commission_id = _seed_commission(engine)
    wakes: list[dict] = []
    service, _manager = _build_rdr(engine, loop=manager_loop, wakes=wakes)

    # The mid-pass flip: the LADDER reads inactive at the hook's
    # re-read (the boundary ``enforcing`` was True — the call site did
    # dispatch the hook).
    monkeypatch.setattr(_mrr, "mission_records_enforce_enabled", lambda: False)

    out = _retire(engine, service, commission_id)

    assert wakes == [], (
        "an inactive-source obligation is NOT 'settled' — the hook must "
        f"require source == 'enforce' on the re-read; got wakes {wakes!r}"
    )
    assert _counter(out, "mission_settled_reevaluations") == 0, (
        "no re-evaluation may be counted for an inactive-source read"
    )
