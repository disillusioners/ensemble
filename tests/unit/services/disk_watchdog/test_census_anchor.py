"""AC1 (disk-cleanup-v2 design §6) — the census-derived rule-6 anchor.

The sidestep this closes: ``storage.latest_anchor`` reads only the
watchdog's OWN anchor table, so a ``kind=disk-cleanup`` lane dispatched
by any OTHER dispatcher (the front door, another instance, a system
wake) wrote no anchor row and the 24 h clock was sidestepped. The rule-6
read now also consults the JOB LEDGER (``latest_reclaim_lane_anchor``)
and takes the NEWEST of the two sources.

Ground truth: a real in-memory SQLite engine (the package conftest);
the front-door lane is a plain ``job_queue_items`` row with a typed
token on its final line and NO anchor row.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlmodel import Session

from daemon.repositories.job_queue.models import JobItem
from daemon.services.disk_watchdog import storage
from daemon.services.disk_watchdog.fences import Fences, LANE_WINDOW_S

from .conftest import watchdog_config

KIND = "disk-cleanup"


def _fences(engine):
    return Fences(engine, watchdog_config())


def _stamp(hours_ago: float = 0.0) -> str:
    return (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(hours=hours_ago)
    ).isoformat()


def _insert_job(
    engine,
    *,
    job_id,
    message,
    state="done",
    created_at=None,
):
    with Session(engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="maintenancer",
                agent_dir="/agents/maintenancer",
                message=message,
                admission_state=state,
                created_at=created_at or _stamp(),
            )
        )
        session.commit()


def test_front_door_lane_anchors_the_window(engine):
    """AC1: a front-door ``kind=disk-cleanup`` lane (a TERMINAL job row,
    NO anchor row) anchors the 24 h window via the ledger."""
    _insert_job(
        engine, job_id="job-front-door-1", message="reclaim\nkind=disk-cleanup"
    )

    row = storage.latest_reclaim_lane_anchor(
        engine, "host:/", kind=KIND, window_s=LANE_WINDOW_S
    )
    assert row is not None
    assert row.job_id == "job-front-door-1"
    assert row.created_at  # the anchor time is the row's created_at

    fences = _fences(engine)
    ok, next_allowed, view = fences.check_lane_window(KIND)
    assert ok is False
    assert next_allowed is not None
    assert view["anchor_source"] == "dispatch-ledger"
    assert view["lane_ref"] == "job-front-door-1"
    assert view["kind"] == KIND

    decision = fences.pre_dispatch(KIND)
    assert decision.admissible is False
    assert decision.anchor_source == "dispatch-ledger"
    assert "rule 6" in decision.reason_text
    assert "dispatch-ledger" in decision.reason_text


def test_live_row_does_not_anchor(engine):
    """A LIVE (queued/active) row is rule 3's business, never the
    terminal-ledger anchor."""
    _insert_job(
        engine,
        job_id="job-live-1",
        message="reclaim\nkind=disk-cleanup",
        state="active",
    )
    row = storage.latest_reclaim_lane_anchor(
        engine, "host:/", kind=KIND, window_s=LANE_WINDOW_S
    )
    assert row is None
    ok, _, view = _fences(engine).check_lane_window(KIND)
    assert ok is True


def test_expired_row_does_not_anchor(engine):
    """A TERMINAL row OLDER than the window does not anchor."""
    _insert_job(
        engine,
        job_id="job-old-1",
        message="reclaim\nkind=disk-cleanup",
        created_at=_stamp(hours_ago=25),
    )
    row = storage.latest_reclaim_lane_anchor(
        engine, "host:/", kind=KIND, window_s=LANE_WINDOW_S
    )
    assert row is None
    ok, _, _ = _fences(engine).check_lane_window(KIND)
    assert ok is True


def test_foreign_kind_row_does_not_anchor_disk_cleanup(engine):
    """The ledger source is KIND-FILTERED: a ``kind=worktree-reclaim``
    row does not anchor a disk-cleanup request (the design §6
    asymmetry; the anchor ROW stays kind-agnostic)."""
    _insert_job(
        engine,
        job_id="job-wt-1",
        message="reclaim\nkind=worktree-reclaim",
    )
    row = storage.latest_reclaim_lane_anchor(
        engine, "host:/", kind=KIND, window_s=LANE_WINDOW_S
    )
    assert row is None
    ok, _, _ = _fences(engine).check_lane_window(KIND)
    assert ok is True
    # ...but the same row DOES anchor its own kind.
    row_wt = storage.latest_reclaim_lane_anchor(
        engine, "host:/", kind="worktree-reclaim", window_s=LANE_WINDOW_S
    )
    assert row_wt is not None
    assert row_wt.job_id == "job-wt-1"


def test_non_token_row_does_not_anchor(engine):
    """Only a row whose FINAL line is the exact token counts."""
    _insert_job(
        engine,
        job_id="job-prose-1",
        message="reclaim\nFinal line: `kind=disk-cleanup`.",
    )
    row = storage.latest_reclaim_lane_anchor(
        engine, "host:/", kind=KIND, window_s=LANE_WINDOW_S
    )
    assert row is None


def test_newest_terminal_row_wins(engine):
    """The newest matching TERMINAL row is the ledger anchor."""
    _insert_job(
        engine,
        job_id="job-older",
        message="reclaim\nkind=disk-cleanup",
        created_at=_stamp(hours_ago=3),
    )
    _insert_job(
        engine,
        job_id="job-newer",
        message="reclaim\nkind=disk-cleanup",
        created_at=_stamp(hours_ago=1),
    )
    row = storage.latest_reclaim_lane_anchor(
        engine, "host:/", kind=KIND, window_s=LANE_WINDOW_S
    )
    assert row is not None
    assert row.job_id == "job-newer"
