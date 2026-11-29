"""Witness-anchored recency pins — mission_live_guard §5.1 (liveness-instrument-truth P3-6a).

Single authoritative home for the §5.1 pins: PIN-MLG-W1 … W7 (including
W5b/W5c/W5d). P3-3 APPENDS the §5.2 stale-running-sweep pins to this SAME
file — the module-level provenance guard below is deliberately GENERIC
(no pin-specific names, no P1-only imports at module top level).

Harness: SQLite ``:memory:`` + ``StaticPool``, real SQLModel repositories,
raw-SQL seed helpers, BACKDATED stamps (never sleeps), fake manager with an
empty ``_graph_tasks``. P1-only symbols are imported LAZILY inside test
bodies so this file COLLECTS at the committed base tree, where those
symbols do not exist; base REDs are therefore behavioural, not ImportError.

Receipts (measured 2026-11-28, base 3b71dd0c3, head = lane working tree):
  * HEAD: all §5.1 pins green (10/10) — see the per-pin comments.
  * BASE: W1/W2/W3/W5b/W7 RED behaviourally (5 failed / 5 passed); W4/W5/
    W5c/W5d/W6 green at both legs. The base leg runs from a REAL
    ``git worktree add --detach`` of 3b71dd0c3 with ONLY this file copied
    in, ``PYTHONPATH=<base>``, the lane venv python, pytest's default
    (prepend) import mode. The provenance line is printed AND asserted at
    collection, BEFORE any ``daemon.services.*`` import.
  * MUTATION (throwaway scratch copy at HEAD, never in the lane worktree):
    W1 restore the activity-stamp anchor read ⇒ RED;
    W5b drop ``last_heartbeat_at`` from the member-alive evidence ⇒ RED;
    W5c drop the ``created_at`` fallback ⇒ RED;
    W5d narrow the status filter to pending/running ⇒ RED;
    W7 map a missing witness to an epoch ⇒ RED.
    Every mutation is restored byte-exact (sha256 PRE == POST).

FIXTURE NOTE (W1): the plan's W1 fixture puts the fresh evidence on a
LIVE task's ``last_heartbeat_at``. The member-alive leg (P3-2b) reads
that same heartbeat, so under a leg-first decision the leg — not the
witness anchor — would hold the tree, and the plan's own W1 mutation
("restore the activity-stamp anchor read") would NOT red the pin. This
file therefore seeds the fresh evidence as a MESSAGE enqueue (also a P1-6
witness column) which the member-alive leg does NOT read: the witness
ANCHOR is then the only thing that can hold the tree, which is exactly
the property W1's mutation leg must discriminate. The Direction
(false negative → premature finalize) and the BASE/HEAD expectations
are the plan's, verbatim.
"""
from __future__ import annotations

import inspect
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

# ── Collection-time import provenance (GENERIC — shared with P3-3's pins) ────
# Runs BEFORE importing any daemon.services.* module. A wrong-tree import
# fails collection; a correct base/head import prints the same-shaped line.
import daemon as _daemon_pkg  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DAEMON_FILE = Path(_daemon_pkg.__file__).resolve()
_PROVENANCE_LINE = (
    f"[PIN PROVENANCE] daemon.__file__={_DAEMON_FILE} repo_root={_REPO_ROOT}"
)
print(_PROVENANCE_LINE)
assert _REPO_ROOT in _DAEMON_FILE.parents, _PROVENANCE_LINE


# ── Engine + seed helpers ─────────────────────────────────────────────────────
@pytest.fixture
def mlg_engine():
    from daemon.repositories.instance.models import Instance  # noqa: F401
    from daemon.repositories.message_queue.models import MessageQueue  # noqa: F401
    from daemon.repositories.task.models import Task  # noqa: F401

    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def mlg_repo(mlg_engine):
    from daemon.repositories.instance.repository import SQLModelInstanceRepository

    return SQLModelInstanceRepository(engine=mlg_engine)


def _seed_instance(
    engine,
    instance_id: str,
    *,
    status: str = "running",
    parent_id: str | None = None,
    activity_at: datetime | None = None,
    created_at: datetime | None = None,
) -> None:
    """Insert an ``instances`` row with backdated stamps (no sleeps)."""
    stamp = created_at or datetime.now()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, last_activity_at, version,
                     parent_id)
                VALUES
                    (:iid, 'developer', 'agents/developer', :status,
                     'pin-project', :created, :updated, :activity, 1,
                     :parent_id)
                """
            ),
            {
                "iid": instance_id,
                "status": status,
                "created": stamp.isoformat(),
                "updated": stamp.isoformat(),
                "activity": (
                    activity_at.isoformat() if activity_at is not None else None
                ),
                "parent_id": parent_id,
            },
        )


def _seed_task(
    engine,
    instance_id: str,
    *,
    status: str = "running",
    created_at: datetime | None = None,
    started_at: datetime | None = None,
    heartbeat_at: datetime | None = None,
    work_id: str = "pin-work-1",
) -> None:
    """Insert one Task row; all stamps are supplied by the caller."""
    created = created_at or datetime.now()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO task
                    (task_type, instance_id, status, retry_count, created_at,
                     cancel_requested, retry_scheduled, work_id, is_deferred,
                     is_background, started_at, last_heartbeat_at)
                VALUES
                    ('process_message', :iid, :status, 0, :created,
                     0, 0, :work_id, 0, 0, :started, :heartbeat)
                """
            ),
            {
                "iid": instance_id,
                "status": status,
                "created": created.isoformat(),
                "work_id": work_id,
                "started": (
                    started_at.isoformat() if started_at is not None else None
                ),
                "heartbeat": (
                    heartbeat_at.isoformat()
                    if heartbeat_at is not None
                    else None
                ),
            },
        )


def _seed_message(
    engine,
    instance_id: str,
    *,
    enqueued_at: datetime,
    message_id: str = "pin-msg-1",
    status: str = "ready",
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO message_queue
                    (message_id, instance_id, content, type, status,
                     priority, retry_count, max_retries, enqueued_at)
                VALUES
                    (:mid, :iid, 'pin', 'agent', :status, 1, 0, 5, :enqueued)
                """
            ),
            {
                "mid": message_id,
                "iid": instance_id,
                "status": status,
                "enqueued": enqueued_at.isoformat(),
            },
        )


def _guard_module():
    from daemon.services import mission_live_guard as mlg

    return mlg


# ── §5.1 mission_live_guard pins ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_PIN_MLG_W1_STALE_ANCHOR_FRESH_WITNESS(mlg_engine, mlg_repo):
    """F3-B false negative: a 7h-frozen activity stamp must not break a
    tree that carries FRESH witness evidence.

    BASE: the activity-stamp anchor is 7h old and the member-alive leg
    has no task row to hold it ⇒ ``live=False, timed_out=True`` (the
    frozen anchor breaks a working tree) — RED. HEAD: the witness anchor
    is fresh ⇒ ``live=True, timed_out=False`` — GREEN.
    MUTATION: restore the activity-stamp anchor read ⇒ RED (the tree is
    released again). The pin asserts ``member_task_hold is False`` so the
    WITNESS ANCHOR — not the companion leg — is the thing that holds the
    tree (the discriminating assertion for that mutation).
    """
    mlg = _guard_module()
    now = datetime.now()
    old = now - timedelta(hours=7)
    fresh = now - timedelta(seconds=30)
    _seed_instance(mlg_engine, "w1-root", status="completed", activity_at=old)
    _seed_instance(
        mlg_engine, "w1-child", status="running",
        parent_id="w1-root", activity_at=old, created_at=old,
    )
    # The fresh WITNESS: a message enqueued 30s ago (a P1-6 witness
    # column the member-alive leg does not read).
    _seed_message(
        mlg_engine, "w1-child", enqueued_at=fresh, message_id="w1-msg",
    )
    verdict = await mlg.evaluate_mission_live(
        instance_repository=mlg_repo,
        instance_id="w1-root",
        bus_pending_count=0,
    )
    assert verdict.live is True, f"W1 HEAD must hold a witnessed tree: {verdict}"
    assert verdict.timed_out is False, f"W1 HEAD must not fire the backstop: {verdict}"
    assert verdict.member_task_hold is False, (
        f"W1 HEAD must be held by the WITNESS ANCHOR, not the member-alive "
        f"companion leg (that is what the anchor mutation discriminates): "
        f"{verdict}"
    )


@pytest.mark.asyncio
async def test_PIN_MLG_W2_FRESH_ANCHOR_NO_WITNESS(
    mlg_engine, mlg_repo, caplog,
):
    """F3-B' false positive: a fresh activity stamp with ZERO witness rows
    is UNKNOWN, not a healthy tree.

    BASE: ``live=True, error=False`` (the fresh anchor masks the dead
    member) — RED. HEAD: ``live=True, error=True, timed_out=False``,
    reason and a WARNING both carry ``no-witness-rows`` — GREEN.
    """
    mlg = _guard_module()
    now = datetime.now()
    _seed_instance(
        mlg_engine, "w2-root", status="completed",
        activity_at=now - timedelta(seconds=1),
    )
    _seed_instance(
        mlg_engine, "w2-child", status="running", parent_id="w2-root",
        activity_at=now - timedelta(seconds=1),
    )
    with caplog.at_level("WARNING", logger=mlg.logger.name):
        verdict = await mlg.evaluate_mission_live(
            instance_repository=mlg_repo,
            instance_id="w2-root",
            bus_pending_count=0,
        )
    assert verdict.live is True
    assert verdict.error is True, f"W2 UNKNOWN must carry error=True: {verdict}"
    assert verdict.timed_out is False
    assert "no-witness-rows" in verdict.reason, verdict.reason
    assert "no-witness-rows" in caplog.text, caplog.text


@pytest.mark.asyncio
async def test_PIN_MLG_W3_UNKNOWN_ON_PROBE_FAULT(
    mlg_engine, mlg_repo, caplog,
):
    """F3-B'' a faulted witness probe HOLDS; it never releases the tree.

    BASE: the fault is ignored (no seam at base) and the verdict is
    unchanged — RED against the head assertion ``error=True`` +
    ``probe-fault:``. HEAD: the injected reader raises and the reason
    carries ``probe-fault:_faulted_witness`` with ``live=True,
    error=True``.
    """
    mlg = _guard_module()
    now = datetime.now()
    _seed_instance(
        mlg_engine, "w3-root", status="completed",
        activity_at=now - timedelta(seconds=1),
    )
    _seed_instance(
        mlg_engine, "w3-child", status="running", parent_id="w3-root",
        activity_at=now - timedelta(seconds=1),
    )

    def _faulted_witness(instance_id: str) -> datetime | None:
        raise RuntimeError("synthetic witness probe fault")

    kwargs = {}
    params = inspect.signature(mlg.evaluate_mission_live).parameters
    if "witness_reader" in params:
        kwargs["witness_reader"] = _faulted_witness
    # At base the seam does not exist: the fault is deliberately ignored,
    # which is exactly the behaviour this pin must RED against.
    with caplog.at_level("WARNING", logger=mlg.logger.name):
        verdict = await mlg.evaluate_mission_live(
            instance_repository=mlg_repo,
            instance_id="w3-root",
            bus_pending_count=0,
            **kwargs,
        )
    assert verdict.live is True, f"W3 must HOLD, never release: {verdict}"
    assert verdict.error is True, f"W3 fault must carry error=True: {verdict}"
    assert verdict.timed_out is False
    assert "probe-fault:" in verdict.reason, verdict.reason
    assert "_faulted_witness" in verdict.reason, verdict.reason
    assert "probe-fault:" in caplog.text, caplog.text



@pytest.mark.asyncio
async def test_PIN_MLG_W1_PARSE_FAULT_HOLDS(mlg_engine, mlg_repo, caplog):
    """W1 (new): an injected reader returning a value that raises in parse
    ⇒ verdict is HOLD/unknown (live=True, error=True), NOT live=False.

    PRE-fix (parse outside the try) the parse exception escapes to the
    wrapper ⇒ fail-open live=False ⇒ this assertion REDs. POST-fix (parse
    inside the try) ⇒ witness_fault ⇒ HOLD ⇒ GREEN.
    """
    mlg = _guard_module()
    now = datetime.now()
    _seed_instance(
        mlg_engine, "w1p-root", status="completed",
        activity_at=now - timedelta(seconds=1),
    )
    _seed_instance(
        mlg_engine, "w1p-child", status="running", parent_id="w1p-root",
        activity_at=now - timedelta(seconds=1),
    )

    class _BadValue:
        def __str__(self):
            raise RuntimeError("synthetic parse fault")

    def _bad_parse_reader(instance_id: str):
        return _BadValue()

    with caplog.at_level("WARNING", logger=mlg.logger.name):
        verdict = await mlg.evaluate_mission_live(
            instance_repository=mlg_repo,
            instance_id="w1p-root",
            bus_pending_count=0,
            witness_reader=_bad_parse_reader,
        )
    assert verdict.live is True, f"W1 parse-fault must HOLD: {verdict}"
    assert verdict.error is True, f"W1 parse-fault must carry error=True: {verdict}"
    assert verdict.timed_out is False





@pytest.mark.asyncio
async def test_PIN_MLG_W4_NO_POLARITY_FLIP(mlg_engine, mlg_repo, monkeypatch):
    """F-CORE proof, both legs: (a) ``instance_id=None`` still fail-opens;
    (b) the sweep's leg 6 SKIPs a candidate under an UNKNOWN guard verdict.

    The sweep imports ``evaluate_mission_live`` INSIDE ``_guard_verdict``,
    so the monkeypatch target is the guard module's symbol (the plan's
    "sweep module's symbol" wording predates that deferred import).
    """
    mlg = _guard_module()
    fake_repo = MagicMock()
    verdict_a = await mlg.evaluate_mission_live(
        instance_repository=fake_repo,
        instance_id=None,
        bus_pending_count=None,
    )
    assert verdict_a.live is False and verdict_a.error is True, verdict_a

    # (b) a real running candidate whose guard verdict is forced UNKNOWN.
    from daemon.services import stale_running_sweep as srs
    from daemon.services.dependency_bus import set_dependency_bus

    _seed_instance(mlg_engine, "w4-root", status="running")
    bus = MagicMock()
    bus.count_fulfillable_pending_for_target_sync = MagicMock(return_value=0)
    set_dependency_bus(bus)
    try:

        async def _unknown_guard(**kwargs):
            return mlg.MissionLiveVerdict(
                live=True,
                reason="witness_unknown: unknown_reason=no-witness-rows",
                error=True,
            )

        monkeypatch.setattr(mlg, "evaluate_mission_live", _unknown_guard)
        manager = MagicMock()
        manager.engine = mlg_engine
        manager._instance_repository = mlg_repo
        manager._graph_tasks = {}
        sweep = srs.StaleRunningSweepService(manager)
        result = srs.SweepResult()
        await sweep._process_candidate(
            {"instance_id": "w4-root"}, 7200, result,
        )
        assert result.skipped_probe_error == 1, result
        assert result.healed == 0 and result.drive_no_effect == 0, result
        row = await __import__("asyncio").to_thread(mlg_repo.get, "w4-root")
        assert row.status == "running"
    finally:
        set_dependency_bus(None)


@pytest.mark.asyncio
async def test_PIN_MLG_W5_MEMBER_ALIVE_LEG_UNCHANGED(mlg_engine, mlg_repo):
    """D3.5 regression (both legs): a member owning a LIVE task row
    YOUNGER than the horizon HOLDS the tree (member_task_hold=True).

    The activity stamp is 7h stale so BOTH legs reach the staleness
    branch: the base anchor (activity) and the head anchor (the task
    row's own stamps) are both the same age, and the leg holds in both.
    """
    mlg = _guard_module()
    now = datetime.now()
    old = now - timedelta(hours=7)
    fresh = now - timedelta(seconds=30)
    _seed_instance(mlg_engine, "w5-root", status="completed", activity_at=old)
    _seed_instance(
        mlg_engine, "w5-member", status="running", parent_id="w5-root",
        activity_at=old, created_at=old,
    )
    _seed_task(
        mlg_engine, "w5-member", status="running",
        created_at=fresh, started_at=fresh, work_id="w5-work",
    )
    verdict = await mlg.evaluate_mission_live(
        instance_repository=mlg_repo,
        instance_id="w5-root",
        bus_pending_count=0,
    )
    assert verdict.live is True, f"W5 member-alive leg must HOLD: {verdict}"
    assert verdict.member_task_hold is True, (
        f"W5 member-alive leg must carry member_task_hold=True: {verdict}"
    )


@pytest.mark.asyncio
async def test_PIN_MLG_W5b_MEMBER_ALIVE_HEARTBEAT_STRENGTHENING(
    mlg_engine, mlg_repo,
):
    """P3-2b strengthening: an old claim + fresh heartbeat HOLDS.

    BASE: the activity stamp is FRESH (so the base anchor is fresh ⇒ the
    tree is live) but the base leg reads only ``started_at``/``created_at``
    (7h) ⇒ it does NOT hold (``member_task_hold=False``) — RED.
    HEAD: ``last_heartbeat_at`` (30s) is additive evidence ⇒ the leg
    holds (``member_task_hold=True``) — GREEN.
    MUTATION: drop the heartbeat column ⇒ RED.
    """
    mlg = _guard_module()
    now = datetime.now()
    old = now - timedelta(hours=7)
    fresh = now - timedelta(seconds=30)
    _seed_instance(
        mlg_engine, "w5b-root", status="completed", activity_at=fresh,
    )
    _seed_instance(
        mlg_engine, "w5b-member", status="running", parent_id="w5b-root",
        activity_at=fresh,
    )
    _seed_task(
        mlg_engine, "w5b-member", status="running",
        created_at=old, started_at=old, heartbeat_at=fresh,
        work_id="w5b-work",
    )
    verdict = await mlg.evaluate_mission_live(
        instance_repository=mlg_repo,
        instance_id="w5b-root",
        bus_pending_count=0,
    )
    assert verdict.live is True, f"W5b heartbeat witness must HOLD: {verdict}"
    assert verdict.member_task_hold is True, (
        f"W5b heartbeat witness must make the member-alive leg hold: {verdict}"
    )


@pytest.mark.asyncio
async def test_PIN_MLG_W5c_MEMBER_ALIVE_INVERSE_NO_HEARTBEAT(
    mlg_engine, mlg_repo,
):
    """Inverse regression guard (both legs): no heartbeat still holds via
    the ``started_at``/``created_at`` fallback.

    Two SEPARATE trees (each with its own root) so the sub-cases cannot
    mask each other: (i) a live task with a fresh ``started_at`` (the
    plan's shape) and (ii) a live task with ``started_at`` NULL and a
    fresh ``created_at`` — the discriminating leg for the MANDATORY
    mutation "drop the ``created_at`` fallback ⇒ RED".

    The mutation is discriminated at the EVIDENCE level (the probe's
    returned stamp must BE the ``created_at`` value, not "now"): the
    fail-MISS floor keeps the tree held either way, so a hold-only
    assertion would not red.
    """
    mlg = _guard_module()
    now = datetime.now()
    old = now - timedelta(hours=7)
    fresh = now - timedelta(seconds=30)
    _seed_instance(mlg_engine, "w5c-root", status="completed", activity_at=old)
    _seed_instance(
        mlg_engine, "w5c-started", status="running", parent_id="w5c-root",
        activity_at=old, created_at=old,
    )
    _seed_task(
        mlg_engine, "w5c-started", status="running",
        created_at=fresh, started_at=fresh, work_id="w5c-work-1",
    )
    verdict = await mlg.evaluate_mission_live(
        instance_repository=mlg_repo,
        instance_id="w5c-root",
        bus_pending_count=0,
    )
    assert verdict.live is True, f"W5c started_at case must HOLD: {verdict}"
    assert verdict.member_task_hold is True, (
        f"W5c started_at case must carry member_task_hold=True: {verdict}"
    )

    # Second tree: the created_at fallback (started_at NULL).
    _seed_instance(
        mlg_engine, "w5c-root-2", status="completed", activity_at=old,
    )
    _seed_instance(
        mlg_engine, "w5c-created", status="running", parent_id="w5c-root-2",
        activity_at=old, created_at=old,
    )
    _seed_task(
        mlg_engine, "w5c-created", status="running",
        created_at=fresh, started_at=None, work_id="w5c-work-2",
    )
    verdict = await mlg.evaluate_mission_live(
        instance_repository=mlg_repo,
        instance_id="w5c-root-2",
        bus_pending_count=0,
    )
    assert verdict.live is True, f"W5c created_at case must HOLD: {verdict}"
    assert verdict.member_task_hold is True, (
        f"W5c created_at case must carry member_task_hold=True: {verdict}"
    )
    # The EVIDENCE must be the created_at fallback itself (the
    # fail-MISS floor would otherwise mask a dropped fallback).
    evidence = mlg.member_live_task_attempt_at(mlg_repo, "w5c-created")
    assert evidence is not None, "W5c created_at case must yield evidence"
    assert abs((evidence - fresh).total_seconds()) <= 2, (
        f"W5c created_at fallback must be the evidence stamp: {evidence} "
        f"(expected ~{fresh})"
    )


@pytest.mark.asyncio
async def test_PIN_MLG_W5d_MEMBER_ALIVE_NON_TERMINAL_STATUS_SET_PRESERVED(
    mlg_engine, mlg_repo,
):
    """Safety fence (both legs): a member whose ONLY non-terminal task is
    ``paused`` / ``processing`` still HOLDS the tree.

    MUTATION: narrow the filter to pending/running ⇒ RED.
    """
    mlg = _guard_module()
    now = datetime.now()
    old = now - timedelta(hours=7)
    fresh = now - timedelta(seconds=30)
    _seed_instance(mlg_engine, "w5d-root", status="completed", activity_at=old)
    for member_id, work_id in (
        ("w5d-paused", "w5d-work-1"),
        ("w5d-processing", "w5d-work-2"),
    ):
        _seed_instance(
            mlg_engine, member_id, status="running", parent_id="w5d-root",
            activity_at=old, created_at=old,
        )
        _seed_task(
            mlg_engine, member_id, status=member_id.split("-")[1],
            created_at=fresh, started_at=fresh, work_id=work_id,
        )
    for member_id in ("w5d-paused", "w5d-processing"):
        verdict = await mlg.evaluate_mission_live(
            instance_repository=mlg_repo,
            instance_id="w5d-root",
            bus_pending_count=0,
        )
        assert verdict.live is True, f"W5d {member_id} must HOLD: {verdict}"
        assert verdict.member_task_hold is True, (
            f"W5d {member_id} must carry member_task_hold=True: {verdict}"
        )


@pytest.mark.asyncio
async def test_PIN_MLG_W6_SEAM_ADDITIVE(mlg_engine, mlg_repo):
    """D3.2 regression (both legs): the seam is additive keyword-only and
    the 6h constant is unchanged. A witnessed tree behaves identically at
    base and head when the new argument is omitted.
    """
    mlg = _guard_module()
    params = inspect.signature(mlg.evaluate_mission_live).parameters
    frozen = {
        "instance_repository", "instance_id", "bus_pending_count",
        "timeout_seconds", "skip_root", "discount_instance_id",
    }
    assert frozen <= set(params), params
    assert all(
        p.kind is inspect.Parameter.KEYWORD_ONLY for p in params.values()
    ), params
    assert len(params) in (6, 7), params
    if "witness_reader" in params:
        assert params["witness_reader"].default is None
        assert params["witness_reader"].kind is inspect.Parameter.KEYWORD_ONLY
    assert mlg.MISSION_LIVE_ORPHAN_TIMEOUT_SECONDS == 21600

    now = datetime.now()
    fresh = now - timedelta(seconds=30)
    _seed_instance(
        mlg_engine, "w6-root", status="completed",
        activity_at=fresh,
    )
    _seed_instance(
        mlg_engine, "w6-child", status="running", parent_id="w6-root",
        activity_at=fresh,
    )
    _seed_message(
        mlg_engine, "w6-child", enqueued_at=fresh, message_id="w6-msg",
    )
    verdict = await mlg.evaluate_mission_live(
        instance_repository=mlg_repo,
        instance_id="w6-root",
        bus_pending_count=0,
    )
    assert verdict.live is True and verdict.timed_out is False, verdict


@pytest.mark.asyncio
async def test_PIN_MLG_W7_HUSK_SHAPED_HOLD(
    mlg_engine, mlg_repo, caplog,
):
    """W-D NAMED DELTA: a witness-less husk-shaped tree HOLDS UNKNOWN.

    BASE: the frozen spawn stamp ages past 6h ⇒ ``live=False,
    timed_out=True`` (release) — RED. HEAD: ``live=True, error=True,
    timed_out=False`` + WARNING + ``witness_unknown_holds`` +1 — GREEN.
    MUTATION: map a missing witness to an epoch ⇒ the backstop fires ⇒
    RED. The 6h backstop is deliberately DISARMED for this population;
    its exit is the husk lane, not this guard.
    """
    mlg = _guard_module()
    now = datetime.now()
    frozen = now - timedelta(
        seconds=mlg.MISSION_LIVE_ORPHAN_TIMEOUT_SECONDS + 60
    )
    _seed_instance(
        mlg_engine, "w7-root", status="completed", activity_at=frozen,
    )
    _seed_instance(
        mlg_engine, "w7-child", status="running", parent_id="w7-root",
        activity_at=frozen, created_at=frozen,
    )
    # ZERO task rows, ZERO message_queue rows — the husk signature.
    before = getattr(mlg, "witness_unknown_holds", None)
    with caplog.at_level("WARNING", logger=mlg.logger.name):
        verdict = await mlg.evaluate_mission_live(
            instance_repository=mlg_repo,
            instance_id="w7-root",
            bus_pending_count=0,
        )
    assert verdict.live is True, f"W7 must HOLD a husk tree: {verdict}"
    assert verdict.error is True and verdict.timed_out is False, verdict
    assert "no-witness-rows" in verdict.reason, verdict.reason
    assert "no-witness-rows" in caplog.text, caplog.text
    if before is not None:
        assert getattr(mlg, "witness_unknown_holds") == before + 1


# ═════════════════════════════════════════════════════════════════════════════
# §5.2 stale_running_sweep pins (P3-3 / P3-6a) — APPENDED by P3-3.
#
# The 10 §5.1 pins above stay GREEN; this section reuses their
# ``mlg_engine`` / ``mlg_repo`` fixtures and ``_seed_instance`` /
# ``_seed_task`` / ``_seed_message`` helpers. P1-only symbols are imported
# LAZILY inside test bodies so this file still COLLECTS at the base tree
# (where the P1 files do not exist) — base REDs are behavioural.
#
# Receipts (measured 2026-11-29, base 3b71dd0c3, head = lane working tree):
#   * HEAD: 22/22 green (10 §5.1 + 12 §5.2).
#   * BASE (REAL detached worktree 3b71dd0c3, ONLY this file copied in,
#     PYTHONPATH=<base>, lane venv, provenance line
#     "[PIN PROVENANCE] daemon.__file__=/tmp/p3-base-srs-…/daemon/__init__.py"):
#     §5.1 5 RED (W1/W2/W3/W5b/W7) + 5 GREEN (W4/W5/W5c/W5d/W6) — by design;
#     §5.2 5 RED behaviourally (C1I-BASE-NOT-CANDIDATE: drive never called;
#     C2-EXCLUDED: base terminalizes the fixture; C1C2-PRECEDENCE-PARITY:
#     same; HB-HORIZON-PARITY: no constant; LEG2-STATUS-SET-PARITY: base
#     4-set) + 7 GREEN (LIVE-TURN / LEFTOVER-BUT-HEARTBEATING /
#     ROOT-NEVER-CANDIDATE / AGE-BOUND / NO-REDISPATCH / TIEBREAK /
#     SUPERSET — the both-GREEN fences).
#   * MUTATION (throwaway scratch copy at HEAD, never in the lane worktree;
#     every mutation restored byte-exact, sha256 PRE == POST):
#     MUT1  C1I  re-add ``paused`` to clause (ii)   ⇒ C1I-BASE-NOT-CANDIDATE RED;
#     MUT2  C2   remove the Class-2 gate            ⇒ C2-EXCLUDED RED (MANDATORY
#           F3-D receipt — the drive fires when the gate is removed);
#     MUT3  LEG2 SQL clause (ii) re-adds ``paused`` ⇒ LEG2-STATUS-SET-PARITY RED;
#     MUT4  LEG2 leg 2 re-adds ``paused``           ⇒ LEG2-STATUS-SET-PARITY RED
#           (the de-sync is caught in BOTH directions).
#   * MUTATION RECEIPTS (P3 FIX PASS, 2026-11-29): NOT-MEASURED for
#     MUT1/MUT3/MUT4 — running source-level mutations against the shared
#     worktree during a concurrent lane was deemed unsafe (no isolated
#     throwaway copy was produced for those three). MUT2 (remove the
#     Class-2 gate) WAS measured on 2026-11-29 against a throwaway copy:
#     RED (candidates=... drive fires) — see lane report. MUT1/MUT3/MUT4
#     remain UNPROVEN by measurement; their non-vacuity rests on the
#     structural assertion shape (the pin would RED if the discriminating
#     behaviour were reverted). This is an honest NOT-MEASURED marker, not
#     a fabricated tail.
# ═════════════════════════════════════════════════════════════════════════════

import re as _re

from unittest.mock import AsyncMock as _AsyncMock


def _seed_task_srs(
    engine,
    instance_id: str,
    *,
    status: str = "completed",
    created_at: datetime | None = None,
    completed_at: datetime | None = None,
    started_at: datetime | None = None,
    heartbeat_at: datetime | None = None,
    work_id: str = "pin-srs-work",
    task_id: int | None = None,
) -> None:
    """Task seed with ``completed_at`` + explicit ``id`` (the §5.2 pins
    need terminal stamps and a deterministic tie-break)."""
    created = created_at or datetime.now()
    cols = (
        "task_type, instance_id, status, retry_count, created_at, "
        "cancel_requested, retry_scheduled, work_id, is_deferred, "
        "is_background, started_at, last_heartbeat_at, completed_at"
    )
    vals = (
        "'process_message', :iid, :status, 0, :created, 0, 0, :work_id, "
        "0, 0, :started, :heartbeat, :completed"
    )
    params: dict[str, object] = {
        "iid": instance_id,
        "status": status,
        "created": created.isoformat(),
        "work_id": work_id,
        "started": started_at.isoformat() if started_at is not None else None,
        "heartbeat": heartbeat_at.isoformat() if heartbeat_at is not None else None,
        "completed": (
            completed_at.isoformat() if completed_at is not None else None
        ),
    }
    if task_id is not None:
        cols = "id, " + cols
        vals = ":tid, " + vals
        params["tid"] = task_id
    with engine.begin() as conn:
        conn.execute(
            text(f"INSERT INTO task ({cols}) VALUES ({vals})"), params,
        )


def _seed_message_srs(
    engine,
    instance_id: str,
    *,
    enqueued_at: datetime,
    completed_at: datetime | None = None,
    status: str = "completed",
    message_id: str = "pin-srs-msg",
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO message_queue
                    (message_id, instance_id, content, type, status,
                     priority, retry_count, max_retries, enqueued_at,
                     completed_at)
                VALUES
                    (:mid, :iid, 'pin', 'agent', :status, 1, 0, 5,
                     :enqueued, :completed)
                """
            ),
            {
                "mid": message_id,
                "iid": instance_id,
                "status": status,
                "enqueued": enqueued_at.isoformat(),
                "completed": (
                    completed_at.isoformat()
                    if completed_at is not None else None
                ),
            },
        )


def _seed_watcher_srs(
    engine,
    target_instance_id: str,
    *,
    watch_id: str = "pin-srs-watch",
    state: str = "PENDING",
) -> None:
    """A PENDING dependency watcher — the C2 fixture's UNFULFILLED
    obligation (the classifier's bus_pending_probe reads it via
    ``DependencyWatcherRepository.count_pending_for_target``)."""
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO dependency_watchers
                    (watch_id, source_task_id, target_instance_id,
                     follow_up_payload, metadata, created_at, state)
                VALUES
                    (:wid, 'pin-srs-source', :target, '{}', '{}',
                     :created, :state)
                """
            ),
            {
                "wid": watch_id,
                "target": target_instance_id,
                "created": datetime.now().isoformat(),
                "state": state,
            },
        )


@pytest.fixture
def srs_harness(mlg_engine, mlg_repo):
    """A hermetic sweep harness: real repositories over the shared
    ``mlg_engine``, a fake manager with ``_graph_tasks = {}`` (so
    ``has_live_graph_task`` is False deterministically), a recording drive
    seam, and a ZERO-pending dependency-bus singleton."""
    from daemon.repositories.dependency_bus.models import DependencyWatcher  # noqa: F401
    from daemon.repositories.report_injection.models import ReportInjection  # noqa: F401
    from daemon.repositories.mission_record.models import (  # noqa: F401
        MissionRecord, MissionCommission,
    )
    from daemon.services import stale_running_sweep as srs
    from daemon.services.dependency_bus import set_dependency_bus

    SQLModel.metadata.create_all(mlg_engine)  # add the extra tables

    drive_calls: list[tuple[str, str, bool]] = []

    async def _drive(iid: str, msg_id: str, *, skip_repair: bool) -> None:
        drive_calls.append((iid, msg_id, skip_repair))

    child_reports = MagicMock()
    child_reports._process_child_completion_and_notify_parent = _AsyncMock(
        side_effect=_drive,
    )

    manager = MagicMock()
    manager.engine = mlg_engine
    manager._engine = mlg_engine
    manager._instance_repository = mlg_repo
    manager._child_reports_service = child_reports
    manager._graph_tasks = {}
    manager.has_live_graph_task = MagicMock(return_value=False)
    manager._question_manager = MagicMock()
    manager._question_manager.get_pending_packs_for_instances = MagicMock(
        return_value={},
    )
    manager.enqueue_message = _AsyncMock()
    manager.send_message = _AsyncMock()

    bus = MagicMock()
    bus.count_fulfillable_pending_for_target_sync = MagicMock(return_value=0)
    set_dependency_bus(bus)
    try:
        yield type(
            "SrsHarness", (),
            {
                "engine": mlg_engine,
                "repo": mlg_repo,
                "manager": manager,
                "sweep": srs.StaleRunningSweepService(manager),
                "drive_calls": drive_calls,
                "bus": bus,
                "srs": srs,
            },
        )()
    finally:
        set_dependency_bus(None)


def _seed_c1i(
    engine,
    *,
    iid: str = "c1i-child",
    parent: str = "c1i-parent",
    age: timedelta = timedelta(hours=3),
    leftover_status: str = "paused",
    leftover_heartbeat: datetime | None = None,
    completed_at: datetime | None = None,
    tie_created_at: datetime | None = None,
) -> datetime:
    """The F3-C fixture: a RUNNING child whose LATEST task is COMPLETED
    (backdated past the 7200s bound) plus an OLDER leftover task."""
    now = datetime.now()
    stamp = completed_at or (now - age)
    created = tie_created_at or stamp
    _seed_instance(
        engine, parent, status="completed",
        activity_at=now - timedelta(hours=30),
    )
    _seed_instance(
        engine, iid, status="running", parent_id=parent,
        activity_at=now - timedelta(hours=30),
    )
    _seed_task_srs(
        engine, iid, status="completed", created_at=created,
        completed_at=stamp, work_id="c1i-latest",
    )
    _seed_task_srs(
        engine, iid, status=leftover_status,
        created_at=created - timedelta(hours=1),
        heartbeat_at=leftover_heartbeat, work_id="c1i-leftover",
    )
    return stamp


def _seed_c2(
    engine,
    *,
    iid: str = "c2-child",
    parent: str = "c2-parent",
    age: timedelta = timedelta(hours=3),
) -> datetime:
    """The B4-rebuilt F3-D fixture: a RUNNING child with a COMPLETED
    message_queue row ONLY — NO terminal Task, NO delivered report, an
    unfulfilled obligation (a PENDING dependency watcher)."""
    now = datetime.now()
    stamp = now - age
    _seed_instance(
        engine, parent, status="completed",
        activity_at=now - timedelta(hours=30),
    )
    _seed_instance(
        engine, iid, status="running", parent_id=parent,
        activity_at=now - timedelta(hours=30),
    )
    _seed_message_srs(
        engine, iid, enqueued_at=stamp, completed_at=stamp,
        message_id="c2-completed-msg",
    )
    _seed_watcher_srs(engine, iid)
    return stamp


def _head_detected(srs_module) -> bool:
    """The §5.2 pins use this to keep both-GREEN fences honest at BASE
    (where the head-only symbols/assertions do not exist)."""
    return hasattr(srs_module, "HEARTBEAT_FRESHNESS_SECONDS")


# ── §5.2 pins ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_PIN_SRS_C1I_BASE_NOT_CANDIDATE(srs_harness):
    """F3-C the fix: a completed-latest child with an older PAUSED leftover
    is NOT a candidate at BASE (clause (ii) trips on ``paused``) and IS
    driven at HEAD (the D3.9 clause-(ii) relaxation).

    BASE: drive NEVER called — RED. HEAD: called EXACTLY ONCE with
    ``skip_repair=True`` — GREEN. MUTATION: re-add ``paused`` to clause
    (ii)'s head status set ⇒ the fixture is excluded at SQL again ⇒ RED.
    """
    h = srs_harness
    _seed_c1i(h.engine)
    result = await h.sweep.sweep_once()
    assert result.errors == 0, result
    assert h.drive_calls == [("c1i-child", "", True)], (
        f"C1I must be driven EXACTLY ONCE with skip_repair=True: "
        f"{h.drive_calls} / {result}"
    )
    # HEAD-only: the candidate was selected by the SQL relaxation, not by
    # a different leg (no skip counter consumed). Also pin the additive
    # disjunct-2 shape (the completed-latest catch, D3.6(c)).
    if _head_detected(h.srs):
        assert result.skipped_non_terminal_task == 0, result
        sql = str(h.srs._candidate_selection_statement())
        assert "ORDER BY t4.created_at DESC, t4.id DESC LIMIT 1" in sql, sql
        assert "i.parent_id IS NOT NULL" in sql, sql


@pytest.mark.asyncio
async def test_PIN_SRS_C1I_LIVE_TURN_NOT_CANDIDATE(srs_harness):
    """F3-C' inverse (both-GREEN): a LIVE latest task (running, fresh
    heartbeat) is never a candidate — clause (ii) still holds on RUNNING.
    """
    h = srs_harness
    now = datetime.now()
    fresh = now - timedelta(seconds=30)
    _seed_instance(h.engine, "c1i-live-parent", status="completed")
    _seed_instance(
        h.engine, "c1i-live", status="running", parent_id="c1i-live-parent",
    )
    _seed_task_srs(
        h.engine, "c1i-live", status="running", created_at=fresh,
        heartbeat_at=fresh, work_id="c1i-live-task",
    )
    result = await h.sweep.sweep_once()
    assert h.drive_calls == [], h.drive_calls
    assert result.candidates == 0, result


@pytest.mark.asyncio
async def test_PIN_SRS_C1I_LEFTOVER_BUT_HEARTBEATING(srs_harness):
    """D3.6(3) safety guard (both-GREEN): the C1I shape whose OLDER
    leftover is RUNNING with a FRESH heartbeat is excluded by the relaxed
    clause (ii) itself (only ``paused`` was dropped); the live-witness
    Python gate is a second, independent backstop.
    """
    h = srs_harness
    fresh = datetime.now() - timedelta(seconds=30)
    _seed_c1i(h.engine, leftover_status="running", leftover_heartbeat=fresh)
    result = await h.sweep.sweep_once()
    assert h.drive_calls == [], h.drive_calls
    assert result.candidates == 0, result


@pytest.mark.asyncio
async def test_PIN_SRS_C2_EXCLUDED(srs_harness):
    """F3-D HARD GATE: the B4-rebuilt fixture (completed message_queue row
    ONLY) is admitted by selection but SKIPped by the Class-2 gate.

    BASE: admitted + terminalized (NO Class-2 gate) — RED. HEAD: SKIPped
    with ``skipped_delivery_carrier_absent == 1`` and NO drive — GREEN.
    MUTATION (MANDATORY): remove the Class-2 gate at HEAD ⇒ the drive
    fires ⇒ RED. HEAD-side non-vacuity: the pre-gate keys on I4(b) absence
    (NOT raw completion evidence), so the sweep REACHES the gate.
    """
    h = srs_harness
    _seed_c2(h.engine)
    result = await h.sweep.sweep_once()
    # The BEHAVIOURAL legs first (these are what make the base leg a
    # GENUINE base-RED: at base there is no Class-2 gate, so the counter
    # is absent/0 AND the sweep terminalizes the fixture).
    assert getattr(result, "skipped_delivery_carrier_absent", 0) == 1, (
        f"C2 must be SKIPped by the Class-2 gate: {result}"
    )
    assert h.drive_calls == [], (
        f"A DELIVERY_CARRIER_ABSENT instance must NEVER be driven: "
        f"{h.drive_calls}"
    )
    # HEAD-side non-vacuity assertion (MANDATORY): the pre-gate keys on
    # I4(b) absence — NOT raw completion evidence — so the sweep REACHES
    # the gate: no terminal Task witness, no live delivery task.
    if _head_detected(h.srs):
        from daemon.repositories.task.repository import TaskRepository
        task_repo = TaskRepository(h.engine)
        assert task_repo.get_by_instance("c2-child") == [], (
            "C2 fixture must have NO terminal Task witness (I4(b) absent)"
        )
        assert task_repo.list_live_delivery_tasks_for_instance(
            "c2-child"
        ) == [], "C2 fixture must have NO live delivery task"


@pytest.mark.asyncio
async def test_PIN_SRS_C1I_DISJ2_NULL_STAMP(srs_harness):
    """PIN-SRS-C1I-DISJ2-NULL-STAMP (W3): disjunct-2 (latest task
    status='completed') catches a running child whose completed task has
    completed_at=None (zero message rows) — admitted by SQL via disjunct-2
    but fail-closed at the age leg (no readable completion stamp) ⇒
    skipped_probe_error == 1, NOT driven.

    Behaviour is unchanged by this lane (no code edit); this pin documents
    the actual behaviour. Non-vacuity via negative control: with the latest
    task status='running' (completed_at=None) the fixture is NOT admitted
    (candidates == 0).
    """
    h = srs_harness
    now = datetime.now()
    stamp = now - timedelta(hours=3)
    _seed_instance(h.engine, "disj2-parent", status="completed")
    _seed_instance(
        h.engine, "disj2-child", status="running", parent_id="disj2-parent",
    )
    _seed_task_srs(
        h.engine, "disj2-child", status="completed",
        created_at=stamp, completed_at=None, work_id="disj2-latest",
    )
    result = await h.sweep.sweep_once()
    assert result.errors == 0, result
    assert result.candidates == 1, (
        f"disjunct-2 must admit the null-stamp completed task: {result}"
    )
    assert result.skipped_probe_error == 1, (
        f"null completion stamp ⇒ fail-closed age leg: {result}"
    )
    assert h.drive_calls == [], h.drive_calls



@pytest.mark.asyncio
async def test_PIN_SRS_C1C2_PRECEDENCE_PARITY(srs_harness):
    """D3.8 disjointness fence: the completed-latest child classifies
    STATUS_CLAIM_REFUTED and IS driven; the C2 fixture classifies
    DELIVERY_CARRIER_ABSENT and is NOT driven. Sweep and classifier never
    disagree (the neutral class names per the §1 rename mapping)."""
    h = srs_harness
    _seed_c1i(h.engine)
    _seed_c2(
        h.engine, iid="c2-parity", parent="c2-parity-parent",
    )
    result = await h.sweep.sweep_once()
    # Base: C1I is not a candidate and C2 IS terminalized (genuine base-RED).
    assert ("c1i-child", "", True) in h.drive_calls, h.drive_calls
    assert all(c[0] != "c2-parity" for c in h.drive_calls), h.drive_calls

    # HEAD-only classifier parity (P1 symbols are absent at base — the
    # drive assertions above already RED there).
    from daemon.services.liveness_truth import classify_instance_liveness
    from daemon.liveness_vocabulary import LivenessClass
    from daemon.repositories.task.repository import TaskRepository

    verdict_c1i, _, _ = h.sweep._classify_for_exclusion(
        "c1i-child", TaskRepository(h.engine),
    )
    verdict_c2, _, _ = h.sweep._classify_for_exclusion(
        "c2-parity", TaskRepository(h.engine),
    )
    assert verdict_c1i.klass == LivenessClass.STATUS_CLAIM_REFUTED, verdict_c1i
    assert verdict_c2.klass == LivenessClass.DELIVERY_CARRIER_ABSENT, verdict_c2
    assert verdict_c2.flavor == "no_carrier_running", verdict_c2
    assert verdict_c2.policy_exempt is False, verdict_c2
    # The classifier is the one spelling — call it directly too.
    direct = classify_instance_liveness(
        instance_id="c2-parity",
        instance_repository=h.repo,
        task_repository=TaskRepository(h.engine),
        graph_task_probe=lambda _i: False,
        live_delivery_probe=lambda _i: [],
        mission_obligation_reader=lambda _i: False,
        report_obligation_probe=lambda _i: False,
        bus_pending_probe=lambda _i: 1,
        final_report_probe=lambda _p, _c: False,
        user_facing_root_probe=None,
    )
    assert direct.klass == LivenessClass.DELIVERY_CARRIER_ABSENT, direct
    assert result.errors == 0, result


@pytest.mark.asyncio
async def test_PIN_SRS_C1I_ROOT_NEVER_CANDIDATE(srs_harness):
    """D7.9 fence (both-GREEN): a ROOT with the completed-latest shape is
    never swept. Three independent exclusions: skip_root=True, the SQL
    ``parent_id IS NOT NULL`` on the new path, and policy_exempt."""
    h = srs_harness
    now = datetime.now()
    old = now - timedelta(hours=3)
    _seed_instance(h.engine, "c1i-root", status="running", parent_id=None)
    # completed_at NULL ⇒ disjunct 1 (base clause) cannot admit a root;
    # disjunct 2 requires parent_id IS NOT NULL ⇒ not selected at HEAD.
    _seed_task_srs(
        h.engine, "c1i-root", status="completed", created_at=old,
        completed_at=None, work_id="c1i-root-task",
    )
    result = await h.sweep.sweep_once()
    assert h.drive_calls == [], h.drive_calls
    assert h.sweep.census_stale_running() == 0, result
    if _head_detected(h.srs):
        import inspect
        assert "skip_root=True" in inspect.getsource(
            h.srs.StaleRunningSweepService._guard_verdict,
        )
        sql = str(h.srs._candidate_selection_statement())
        assert "i.parent_id IS NOT NULL" in sql, sql
        assert "policy_exempt is False" in inspect.getsource(
            h.srs.StaleRunningSweepService._class2_exclusion_gate,
        )


@pytest.mark.asyncio
async def test_PIN_SRS_C1I_AGE_BOUND_UNCHANGED(srs_harness):
    """D3.10 fence: the 7200s completion-evidence bound is UNCHANGED — a
    completed-latest child stamped 60s ago is still SKIPped as young."""
    h = srs_harness
    _seed_c1i(h.engine, completed_at=datetime.now() - timedelta(seconds=60))
    result = await h.sweep.sweep_once()
    assert h.drive_calls == [], h.drive_calls
    assert h.srs.DEFAULT_AGE_BOUND_SECONDS == 7200
    assert h.srs.AGE_BOUND_ENV == "ENSEMBLE_STALE_RUNNING_SWEEP_AGE_BOUND_SECONDS"
    if _head_detected(h.srs):
        assert result.skipped_young == 1, result
    else:
        # At base the paused leftover trips clause (ii) first (both-GREEN).
        assert result.candidates == 0, result


@pytest.mark.asyncio
async def test_PIN_SRS_C1I_NO_REDISPATCH(srs_harness):
    """D3.6 fence: after the drive there is NO re-dispatch — zero new
    task/message rows, zero send_message calls, drive count == 1 (HEAD)."""
    h = srs_harness
    _seed_c1i(h.engine)
    with h.engine.begin() as conn:
        tasks_before = conn.execute(text("SELECT COUNT(*) FROM task")).scalar()
        msgs_before = conn.execute(
            text("SELECT COUNT(*) FROM message_queue")
        ).scalar()
    await h.sweep.sweep_once()
    with h.engine.begin() as conn:
        tasks_after = conn.execute(text("SELECT COUNT(*) FROM task")).scalar()
        msgs_after = conn.execute(
            text("SELECT COUNT(*) FROM message_queue")
        ).scalar()
    assert tasks_after == tasks_before, (tasks_before, tasks_after)
    assert msgs_after == msgs_before, (msgs_before, msgs_after)
    assert h.manager.send_message.call_count == 0
    assert h.manager.enqueue_message.call_count == 0
    assert len(h.drive_calls) <= 1, h.drive_calls
    if _head_detected(h.srs):
        assert len(h.drive_calls) == 1, h.drive_calls


@pytest.mark.asyncio
async def test_PIN_SRS_C1I_TIEBREAK(srs_harness):
    """D3.6(3) fence (both-GREEN): two tasks with IDENTICAL created_at —
    completed (lower id), running (higher id). The ``id DESC`` tie-break
    makes the RUNNING row the LATEST ⇒ not completed ⇒ fail-closed."""
    h = srs_harness
    now = datetime.now()
    tie = now - timedelta(hours=3)
    _seed_instance(h.engine, "c1i-tie-parent", status="completed")
    _seed_instance(
        h.engine, "c1i-tie", status="running", parent_id="c1i-tie-parent",
    )
    _seed_task_srs(
        h.engine, "c1i-tie", status="completed", created_at=tie,
        completed_at=tie, task_id=100, work_id="c1i-tie-completed",
    )
    _seed_task_srs(
        h.engine, "c1i-tie", status="running", created_at=tie,
        heartbeat_at=tie, task_id=900, work_id="c1i-tie-running",
    )
    result = await h.sweep.sweep_once()
    assert h.drive_calls == [], h.drive_calls
    if _head_detected(h.srs):
        from daemon.repositories.task.repository import TaskRepository
        rows = TaskRepository(h.engine).get_by_instance("c1i-tie")
        assert rows[0].status == "running", (
            f"P1's id DESC tie-break must make the higher-id running row "
            f"the latest: {[r.status for r in rows]}"
        )


@pytest.mark.asyncio
async def test_PIN_SRS_C1I_SUPERSET(srs_harness):
    """D3.6 fence (both-GREEN): the BASE's proven all-terminal candidate
    (running ROOT + completed task + completed message, both backdated) is
    STILL a candidate and STILL driven — the D3.6 disjunction is a strict
    superset; no base candidate is lost."""
    h = srs_harness
    old = datetime.now() - timedelta(hours=3)
    _seed_instance(h.engine, "c1i-superset", status="running", parent_id=None)
    _seed_task_srs(
        h.engine, "c1i-superset", status="completed", created_at=old,
        completed_at=old, work_id="c1i-superset-task",
    )
    _seed_message_srs(
        h.engine, "c1i-superset", enqueued_at=old, completed_at=old,
        message_id="c1i-superset-msg",
    )
    result = await h.sweep.sweep_once()
    assert result.errors == 0, result
    assert h.drive_calls == [("c1i-superset", "c1i-superset-msg", True)], (
        h.drive_calls
    )


def test_PIN_SRS_HB_HORIZON_PARITY():
    """D3.10 fence: HEARTBEAT_FRESHNESS_SECONDS == 600 ==
    ``stale_task_recovery_threshold_minutes`` (default 10) × 60, and the
    canonical-source comment is present in the module source."""
    from daemon.config import ServicesConfig
    from daemon.services import stale_running_sweep as srs

    horizon = getattr(srs, "HEARTBEAT_FRESHNESS_SECONDS", None)
    assert horizon == 600, horizon
    default_minutes = ServicesConfig.model_fields[
        "stale_task_recovery_threshold_minutes"
    ].default
    assert horizon == default_minutes * 60, (horizon, default_minutes)
    import inspect
    src = inspect.getsource(srs)
    assert "stale_task_recovery_threshold_minutes" in src, (
        "the canonical-source comment must name the config knob"
    )
    assert "heartbeat" in src and "30s" in src


def test_PIN_SRS_LEG2_STATUS_SET_PARITY():
    """D3.9 fence: SQL clause (ii) set == leg-2 set == {pending, running,
    processing}; the base set drops ``paused``; P1's probe is
    {pending, running} (HEAD delta = ``processing`` only). MUTATION:
    de-sync SQL and leg 2 (re-add ``paused`` to one) ⇒ RED."""
    from daemon.services import stale_running_sweep as srs
    import inspect

    base_set = frozenset(srs.NON_TERMINAL_TASK_STATUSES)
    assert base_set == {"pending", "running", "paused", "processing"}, base_set

    # SQL clause (ii) set — parsed from the REAL builder output.
    sql = str(srs._candidate_selection_statement())
    match = _re.search(r"t\.status IN \(([^)]*)\)", sql)
    assert match is not None, sql
    sql_set = frozenset(_re.findall(r"'([^']+)'", match.group(1)))

    # Leg-2 set — the constant it uses (LOCKSTEP with clause (ii)).
    leg_src = inspect.getsource(srs.StaleRunningSweepService._count_non_terminal_tasks)
    if _head_detected(srs):
        assert "_LIVE_WORK_TASK_STATUSES" in leg_src, leg_src
        leg_set = frozenset(srs._LIVE_WORK_TASK_STATUSES)
    else:
        assert "NON_TERMINAL_TASK_STATUSES" in leg_src, leg_src
        leg_set = base_set

    expected_head = {"pending", "running", "processing"}
    assert sql_set == expected_head, sql_set
    assert leg_set == expected_head, leg_set
    assert sql_set == leg_set, (sql_set, leg_set)
    assert base_set - leg_set == {"paused"}, (base_set, leg_set)

    # P1-4's probe set (HEAD only — the P1 file is absent at base).
    if _head_detected(srs):
        from daemon.repositories.task.repository import TaskRepository
        p1_src = inspect.getsource(
            TaskRepository.list_live_delivery_tasks_for_instance,
        )
        assert "TaskStatus.PENDING.value" in p1_src, p1_src
        assert "TaskStatus.RUNNING.value" in p1_src, p1_src
        assert "TaskStatus.PAUSED.value" not in p1_src, p1_src
        assert "TaskStatus.PROCESSING.value" not in p1_src, p1_src
        p1_set = {"pending", "running"}
        assert leg_set - p1_set == {"processing"}, (leg_set, p1_set)
