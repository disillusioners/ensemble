"""The settle credit path — anchor-gated credence + the dispatch-ledger fallback.

THE NULL WRITER, pinned shut. The disk-watchdog settle is anchor-gated:
``_check_lane_outcome`` reads ``storage.latest_anchor`` (the watchdog's
OWN anchor table — written only by the internal dispatch's rule-6
reservation) and takes the anchor's ``lane_ref``. A lane dispatched ANY
other way (front door, another Ari, a system wake) freed real gigabytes
the ledger booked as nothing. This file pins BOTH documented cures:

* the CREDENCE fallback — when no anchor row exists, the settle reads
  the DISPATCH LEDGER (``storage.latest_dispatch_ledger_anchor`` over
  the actuation anchor vocabulary ``ANCHOR_KINDS``) and credits the
  newest TERMINAL in-window lane whose commission's final line is
  ``kind=<token>`` — exactly the contract the rule-6 fence's ledger
  read already trusts;
* the AUTHORISED-LANE supply path —
  ``actuation.anchor_external_lane`` writes the same anchor row the
  internal dispatch writes (same table, stamps, vocabulary; fail-closed
  on any input outside the vocabulary), and the row CLAIMS the 24 h
  rule-6 window like any anchor.

KEEP-UNCHANGED pins (the fences and the credit order are NOT weakened):

* PD-4a stays FIRST: ``bytes_deleted`` wins; ``bytes_reclaimed -
  bytes_archived`` is the split credit; a legacy-only
  ``bytes_reclaimed`` is credited VERBATIM; ``bytes_archived`` alone
  credits 0 (archived bytes are never a reclaim);
* the v0.33.17 stage-tree receipt fallback keeps working, keyed on the
  kind the effective anchor (row OR ledger view) carries;
* no anchor row is fabricated by the fallback (the credence view is
  read-only), and a FAILED ledger lane still alerts + arms the post-void
  backoff WITHOUT a void (there is no row to void).

Hermetic: the in-memory SQLite engine of the conftest stands in for the
daemon's own pool (K4(a)); no live DB, no network, no host-disk read.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlmodel import Session

from daemon.repositories.job_queue.models import JobItem
from daemon.services.disk_watchdog import actuation, lane_state, storage
from daemon.services.disk_watchdog.actuation import (
    ANCHOR_KINDS,
    KIND_DISK_CLEANUP,
    KIND_STAGE_TREE,
    KIND_WORKTREE_RECLAIM,
    anchor_external_lane,
)
from daemon.services.disk_watchdog.fences import Fences

# Reuse the settle-test harness (the same wiring the M2 pins use).
from tests.unit.services.disk_watchdog.conftest import watchdog_config
from tests.unit.services.disk_watchdog.test_run_now import (
    _QuietAlerter,
    _service,
)
from tests.unit.services.disk_watchdog.conftest import FakeManager, FakeRoomService

NOOP_THRESHOLD = 1024


# ── fixtures / builders ────────────────────────────────────────────────────


def _cfg(**overrides):
    base = dict(
        mount="/",
        cap_ratio=0.91,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        noop_threshold_bytes=NOOP_THRESHOLD,
        valid=True,
    )
    base.update(overrides)
    return watchdog_config(**base)


class _MappingJobRepository:
    """The job repository seam: job_id → terminal JobItem stand-in."""

    def __init__(self, jobs):
        self._jobs = dict(jobs)

    def get(self, lane_ref):
        return self._jobs.get(lane_ref)


class _LaneJobQueueService:
    """A job queue service whose repository exposes a lane mapping."""

    def __init__(self, jobs):
        self._repository = _MappingJobRepository(jobs)


class _MappingTaskRepository:
    """The manager's task repository: work_id → stored Task.result."""

    def __init__(self, results):
        self._results = dict(results)

    def get_by_work_id(self, work_id):
        found = self._results.get(work_id)
        return None if found is None else SimpleNamespace(result=found)


class _SettleManager(FakeManager):
    """A manager wired with the lane mapping and the result mapping."""

    def __init__(self, jobs=None, results=None):
        super().__init__(
            job_service=_LaneJobQueueService(jobs or {}),
            room_service=FakeRoomService(),
        )
        self._task_repo = _MappingTaskRepository(results or {})


def _svc(engine, *, jobs=None, results=None):
    """The service wiring with a QUIET alerter (emissions recorded)."""
    job_service = _LaneJobQueueService(jobs or {})
    manager = _SettleManager(jobs=jobs, results=results)
    svc = _service(engine, cfg=_cfg(), job_service=job_service, manager=manager)
    assert isinstance(svc.alerter, _QuietAlerter)
    # svc.loop stays None: _hand_off runs each alert synchronously on a
    # fresh loop, so emissions are asserted without async plumbing.
    return svc


def _done_job(job_id, *, terminal_reason="completed", failed_at=None):
    """A terminal JobItem stand-in (done + completed by default)."""
    return SimpleNamespace(
        job_id=job_id,
        admission_state="done",
        terminal_reason=terminal_reason,
        failed_at=failed_at,
        instance_id=f"inst-{job_id}",
    )


def _ledger_job(
    engine,
    *,
    job_id,
    kind_token,
    created_at,
    admission_state="done",
    terminal_reason="completed",
    failed_at=None,
    message_body="sweep the scratch classes",
):
    """A REAL ``job_queue_items`` row: the dispatch LEDGER entry.

    The commission's final line carries the frozen ``kind=`` token —
    the same grammar the rule-6 fence and the census parse.
    """
    row = JobItem(
        job_id=job_id,
        agent_id="maintenancer",
        agent_dir="/tmp/agents/maintenancer",
        message=message_body + "\nkind=" + kind_token,
        source="system",
        project_id="p",
        priority=5,
        terminal_reason=terminal_reason,
        admission_state=admission_state,
        instance_id="inst-" + job_id,
        failed_at=failed_at,
        job_metadata={},
        created_at=created_at,
    )
    with Session(engine) as session:
        session.add(row)
        session.commit()
    return row


def _task_result(content: str) -> str:
    """The stored Task.result envelope (the service unwraps ``content``)."""
    return json.dumps(
        {"success": True, "message_id": "m-1", "content": content}
    )


def _pd4a_result(
    *,
    bytes_reclaimed=None,
    bytes_deleted=None,
    bytes_archived=None,
    actions=("rm-batch-1",),
) -> str:
    """The canonical PD-4a block inside the agent turn (fenced)."""
    metrics: dict = {"inodes_reclaimed": 0}
    if bytes_reclaimed is not None:
        metrics["bytes_reclaimed"] = bytes_reclaimed
    if bytes_deleted is not None:
        metrics["bytes_deleted"] = bytes_deleted
    if bytes_archived is not None:
        metrics["bytes_archived"] = bytes_archived
    block = {
        "lane": "disk-sweep",
        "status": "ok",
        "measured_at": "2027-01-02T12:00:00",
        "summary": "sweep ran to completion",
        "metrics": metrics,
        "actions_taken": list(actions),
        "recommendations": [],
        "evidence_paths": [],
    }
    return _task_result(
        "sweep finished\n```json\n" + json.dumps(block) + "\n```\n"
    )


def _hours_ago(h: float) -> str:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return (now - timedelta(hours=h)).isoformat()


def _settled_alerts(svc):
    return [
        e for e in svc.alerter.emissions if "SETTLED" in str(e.get("text", ""))
    ]


# ── the NULL WRITER cure: the dispatch-ledger credence fallback ───────────


def test_ledger_lane_with_no_anchor_row_is_credited(engine):
    """A lane the watchdog did NOT dispatch settles productively.

    Precondition: NO anchor row (the NULL WRITER shape). The ledger
    fallback discovers the terminal in-window ``kind=`` lane, the PD-4a
    block credits 4096 B, the lane state advances, the SETTLED alert
    fires ONCE — and NO anchor row is fabricated (the credence view is
    read-only).
    """
    svc = _svc(
        engine,
        jobs={"lane-ledger-1": _done_job("lane-ledger-1")},
        results={"lane-ledger-1": _pd4a_result(bytes_reclaimed=4096)},
    )
    population = svc.fences.population()
    _ledger_job(
        engine,
        job_id="lane-ledger-1",
        kind_token="disk-cleanup",
        created_at=_hours_ago(0.0),
    )
    assert storage.latest_anchor(engine, population) is None

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_lane_ref == "lane-ledger-1"
    assert state.last_outcome == "productive"
    assert state.last_reclaimed_bytes == 4096
    # the fallback never writes a row
    assert storage.latest_anchor(engine, population) is None
    # ONE settle alert with the credited bytes
    settled = _settled_alerts(svc)
    assert len(settled) == 1
    assert settled[0]["payload"]["reclaimed_bytes"] == 4096
    assert settled[0]["payload"]["lane_ref"] == "lane-ledger-1"


def test_ledger_settle_is_idempotent_per_lane(engine):
    """A second observe of the same ledger lane settles nothing."""
    svc = _svc(
        engine,
        jobs={"lane-ledger-idem": _done_job("lane-ledger-idem")},
        results={"lane-ledger-idem": _pd4a_result(bytes_reclaimed=4096)},
    )
    population = svc.fences.population()
    _ledger_job(
        engine,
        job_id="lane-ledger-idem",
        kind_token="disk-cleanup",
        created_at=_hours_ago(0.0),
    )
    svc._check_lane_outcome()
    assert len(_settled_alerts(svc)) == 1
    svc._check_lane_outcome()
    assert len(_settled_alerts(svc)) == 1, "the settle re-alerted"
    state = lane_state.read_state(engine, population)
    assert state.last_lane_ref == "lane-ledger-idem"
    assert state.last_outcome == "productive"


def test_ledger_lane_out_of_window_is_not_credited(engine):
    """A 25 h old ledger lane is OUT of the 24 h window: no settle."""
    svc = _svc(
        engine,
        jobs={"lane-stale-1": _done_job("lane-stale-1")},
        results={"lane-stale-1": _pd4a_result(bytes_reclaimed=4096)},
    )
    population = svc.fences.population()
    _ledger_job(
        engine,
        job_id="lane-stale-1",
        kind_token="disk-cleanup",
        created_at=_hours_ago(25.0),
    )

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_lane_ref == ""
    assert state.last_outcome == "unknown"
    assert _settled_alerts(svc) == []


def test_no_lane_no_settle(engine):
    """No anchor row AND no ledger lane: nothing settles, nothing alerts."""
    svc = _svc(engine)
    population = svc.fences.population()

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_lane_ref == ""
    assert svc.alerter.emissions == []


def test_ledger_fallback_picks_the_newest_lane_across_kinds(engine):
    """Two external lanes in-window: the NEWEST dispatch moment wins.

    ``disk-cleanup`` (2 h ago) vs ``worktree-reclaim`` (1 h ago) — the
    settle credits the worktree-reclaim lane, the same newest-wins rule
    the fence's effective-anchor read applies.
    """
    svc = _svc(
        engine,
        jobs={
            "lane-dc-old": _done_job("lane-dc-old"),
            "lane-wr-new": _done_job("lane-wr-new"),
        },
        results={
            "lane-dc-old": _pd4a_result(bytes_reclaimed=2048),
            "lane-wr-new": _pd4a_result(bytes_reclaimed=8192),
        },
    )
    population = svc.fences.population()
    _ledger_job(
        engine,
        job_id="lane-dc-old",
        kind_token="disk-cleanup",
        created_at=_hours_ago(2.0),
    )
    _ledger_job(
        engine,
        job_id="lane-wr-new",
        kind_token="worktree-reclaim",
        created_at=_hours_ago(1.0),
    )

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_lane_ref == "lane-wr-new"
    assert state.last_outcome == "productive"
    assert state.last_reclaimed_bytes == 8192


def test_ledger_failed_lane_alerts_and_backs_off_without_a_void(engine):
    """A FAILED external lane: critical alert + post-void backoff, NO void.

    There is no anchor row to void (the ledger view carries id=None) —
    the failed branch must not crash on the void and must still arm the
    K2 post-void backoff (the retry gate) and record ``failed``.
    """
    svc = _svc(
        engine,
        jobs={
            "lane-ledger-fail": _done_job(
                "lane-ledger-fail",
                terminal_reason="failed",
                failed_at=_hours_ago(0.1),
            )
        },
        results={},
    )
    population = svc.fences.population()
    _ledger_job(
        engine,
        job_id="lane-ledger-fail",
        kind_token="disk-cleanup",
        created_at=_hours_ago(0.2),
        terminal_reason="failed",
        failed_at=_hours_ago(0.1),
    )

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_lane_ref == "lane-ledger-fail"
    assert state.last_outcome == "failed"
    # the K2 post-void backoff IS the failed lane's retry gate
    assert storage.backoff_until(engine, population) is not None
    # still no anchor row — and no crash
    assert storage.latest_anchor(engine, population) is None
    critical = [
        e for e in svc.alerter.emissions if e.get("severity") == "critical"
    ]
    assert critical, "the failed ledger lane was silent"
    assert "TERMINAL" in str(critical[0].get("text", ""))
    payload = critical[0]["payload"]
    assert payload["lane_ref"] == "lane-ledger-fail"
    assert payload["anchor_id"] is None
    assert payload["anchor_source"] == "dispatch-ledger"


# ── PD-4a stays FIRST through the ledger path ──────────────────────────────


def test_pd4a_split_credit_through_the_ledger_path(engine):
    """PD-4a first: ``bytes_reclaimed − bytes_archived`` is the credit."""
    svc = _svc(
        engine,
        jobs={"lane-split-1": _done_job("lane-split-1")},
        results={
            "lane-split-1": _pd4a_result(
                bytes_reclaimed=5000, bytes_archived=1000
            )
        },
    )
    population = svc.fences.population()
    _ledger_job(
        engine,
        job_id="lane-split-1",
        kind_token="disk-cleanup",
        created_at=_hours_ago(0.0),
    )

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "productive"
    assert state.last_reclaimed_bytes == 4000


def test_archived_only_ledger_lane_settles_noop(engine):
    """ARCHIVED bytes are NEVER credited: archived-only settles no-op."""
    svc = _svc(
        engine,
        jobs={"lane-arch-1": _done_job("lane-arch-1")},
        results={
            "lane-arch-1": _pd4a_result(
                bytes_archived=5000, actions=("archive-1",)
            )
        },
    )
    population = svc.fences.population()
    _ledger_job(
        engine,
        job_id="lane-arch-1",
        kind_token="disk-cleanup",
        created_at=_hours_ago(0.0),
    )

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "no-op"
    assert state.last_reclaimed_bytes == 0


# ── the v0.33.17 stage-tree fallback keeps working, keyed on the kind ──────


def test_stage_tree_ledger_lane_credits_via_the_receipt_fallback(engine):
    """``kind=stage-tree`` + a receipt: ``bytes_freed`` is credited.

    PD-4a finds NOTHING in the receipt, the stage-tree fallback keys on
    the kind carried by the LEDGER view, and the retired path supplies
    the non-empty action list — the credited path survives the ledger
    fallback unchanged.
    """
    receipt = {
        "bytes_freed": 4096,
        "retire": [
            {
                "path": "/tmp/wt-stage-old",
                "verdict": "RETIRE",
                "reasons": ["aged"],
            }
        ],
        "keep": [],
        "refuse": [],
    }
    svc = _svc(
        engine,
        jobs={"lane-stage-1": _done_job("lane-stage-1")},
        results={"lane-stage-1": _task_result(json.dumps(receipt))},
    )
    population = svc.fences.population()
    _ledger_job(
        engine,
        job_id="lane-stage-1",
        kind_token="stage-tree",
        created_at=_hours_ago(0.0),
    )

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_lane_ref == "lane-stage-1"
    assert state.last_outcome == "productive"
    assert state.last_reclaimed_bytes == 4096


# ── the authorised-lane supply path: anchor_external_lane ──────────────────


def test_external_anchor_row_is_credited_first_class(engine):
    """The documented supply path lands in the credited settle.

    ``anchor_external_lane`` writes the row the internal dispatch would
    have written; ``latest_anchor`` finds it; the settle credits the
    lane productively and the row STANDS (a productive lane never
    voids its anchor).
    """
    svc = _svc(
        engine,
        jobs={"lane-ext-1": _done_job("lane-ext-1")},
        results={"lane-ext-1": _pd4a_result(bytes_reclaimed=2048)},
    )
    population = svc.fences.population()
    anchor_id = anchor_external_lane(
        engine,
        kind=KIND_DISK_CLEANUP,
        lane_ref="lane-ext-1",
        population=population,
    )
    assert anchor_id is not None
    row = storage.latest_anchor(engine, population)
    assert row is not None
    assert row.lane_ref == "lane-ext-1"
    assert row.kind == "disk-cleanup"
    assert row.population == population

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "productive"
    assert state.last_reclaimed_bytes == 2048
    assert storage.latest_anchor(engine, population) is not None


def test_external_anchor_claims_the_rule6_window(engine):
    """The supplied row CLAIMS the 24 h window — no fence is weakened."""
    population = "host:/"
    anchor_id = anchor_external_lane(
        engine,
        kind=KIND_DISK_CLEANUP,
        lane_ref="lane-ext-bar",
        population=population,
    )
    assert anchor_id is not None
    fences = Fences(engine, _cfg())
    admissible, _next_at, view = fences.check_lane_window(
        KIND_DISK_CLEANUP, population
    )
    assert admissible is False, "the external anchor did NOT bar rule 6"
    assert view.get("anchor_source") == "anchor-row"
    assert view.get("lane_ref") == "lane-ext-bar"


def test_external_anchor_refuses_out_of_vocabulary_and_empty_inputs(engine):
    """Fail-closed: an unknown kind, an empty ref, an empty population.

    A refusal writes NOTHING (never a partial row) — an anchor row on a
    kind outside ``ANCHOR_KINDS`` would be a second, looser vocabulary
    beside the frozen one.
    """
    population = "host:/"
    assert anchor_external_lane(
        engine, kind="not-a-kind", lane_ref="lane-x", population=population
    ) is None
    assert anchor_external_lane(
        engine, kind=KIND_DISK_CLEANUP, lane_ref="  ", population=population
    ) is None
    assert anchor_external_lane(
        engine, kind=KIND_DISK_CLEANUP, lane_ref="lane-x", population=""
    ) is None
    assert storage.latest_anchor(engine, population) is None


def test_anchor_vocabulary_is_exactly_the_actuation_vocabulary():
    """The credited kinds are EXACTLY the kinds the actuator dispatches.

    A kind added to the actuator's target map is credited automatically;
    a kind the actuator cannot dispatch is never credited.
    """
    assert ANCHOR_KINDS == tuple(actuation.KIND_TARGET_AGENT)
    assert set(ANCHOR_KINDS) == {
        KIND_DISK_CLEANUP,
        KIND_WORKTREE_RECLAIM,
        KIND_STAGE_TREE,
    }


def test_ledger_wrapper_picks_the_newest_row(engine):
    """The storage wrapper: newest ``(created_at, job_id)`` across kinds.

    Direct leg on ``latest_dispatch_ledger_anchor``: two in-window rows
    of DIFFERENT kinds — the newer one wins regardless of the iteration
    order of the kind vocabulary.
    """
    _ledger_job(
        engine,
        job_id="wrap-older",
        kind_token="worktree-reclaim",
        created_at=_hours_ago(3.0),
    )
    _ledger_job(
        engine,
        job_id="wrap-newer",
        kind_token="disk-cleanup",
        created_at=_hours_ago(1.0),
    )
    row = storage.latest_dispatch_ledger_anchor(
        engine, "host:/", kinds=ANCHOR_KINDS, window_s=24 * 3600
    )
    assert row is not None
    assert row.job_id == "wrap-newer"
    # and None when nothing matches
    assert (
        storage.latest_dispatch_ledger_anchor(
            engine, "host:/", kinds=("stage-tree",), window_s=24 * 3600
        )
        is None
    )
