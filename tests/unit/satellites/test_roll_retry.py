"""Roll + retry + DD1/DD2/DD3/DD4/DD5/DD6/DD7 unit pins (G1–G6)."""

from __future__ import annotations

import asyncio
import json
import logging

import pytest

from daemon.repositories.satellites.models import (
    OUTCOME_ENSURE_EXCEPTION,
    OUTCOME_START_FAILED_UNIT_BUSY,
    OUTCOME_START_PENDING,
    OUTCOME_START_PENDING_WRITE_FAILED,
    OUTCOME_STARTED_LOST_RACE,
    OUTCOME_STARTED_OK,
    OUTCOME_STARTED_UNHEALTHY,
)
from daemon.satellites import backoff as BK
from daemon.satellites import ensure as EN
from daemon.satellites import start_unit as SU
from daemon.services import port_holder as PH
from tests.unit.satellites.test_ensure import (
    PORT,
    RecordingRepo,
    Recorder,
    SELF_ROOT,
    TOKEN,
    _occupancy,
    _probe,
    _snapshot,
    make_deps,
    run_ensure,
)


# ── backoff bounds ──────────────────────────────────────────────────────────
def test_backoff_bounds_default_schedule():
    p = BK.RollRetryParams()
    bo = BK.BoundedBackoff(p)
    waits = []
    for _ in range(p.max_attempts - 1):
        w = bo.grant()
        if w is None:
            break
        bo.record_wait(w)
        waits.append(w)
    # 5 waits (max_attempts=6) honoring per-wait cap 5 and total cap 20.
    assert waits == [0.5, 1.0, 2.0, 4.0, 5.0]
    assert bo.waited_total_s <= 20.0


def test_backoff_per_wait_cap_and_total_cap():
    p = BK.RollRetryParams(base_delay_s=10.0, per_wait_cap_s=2.0, total_cap_s=3.0, max_attempts=10)
    bo = BK.BoundedBackoff(p)
    w1 = bo.grant(); bo.record_wait(w1)
    w2 = bo.grant(); bo.record_wait(w2)
    assert w1 == 2.0
    assert w2 == 1.0  # trimmed to remaining total
    assert bo.next_wait() is None


def test_backoff_from_mapping_tolerant():
    assert BK.RollRetryParams.from_mapping(None) == BK.RollRetryParams()
    assert BK.RollRetryParams.from_mapping({"max_attempts": "bad"}) == BK.RollRetryParams()


# ── DD2 lost-race reclassification: peer verified vs not ────────────────────
async def test_lost_race_peer_verified_is_lost_race_no_alarm():
    repo, rec = RecordingRepo(), Recorder()
    old = _snapshot(pid=8888, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-old/ensemble-prod")
    fresh = _snapshot(pid=9999, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-new/ensemble-prod")
    peer_holder = old  # same pid as the initial holder so the peer check aligns

    async def start_fn(plan):
        rec.add("start", plan.argv)
        return SU.StartCall(ok=False, refused_reason="already-exists", returncode=1, stderr="collision")

    deps = make_deps(
        rec,
        living_flags=(True, True),
        occupancy=[_occupancy((old,)), _occupancy((fresh,))],
        kingdom_release="v-new",
        version_by_pid={8888: ("different", "v-old"), 9999: ("same", "v-new")},
    )
    deps.start_fn = start_fn
    # collider (peer) is a healthy serving unit
    deps.query_state_fn = lambda unit_name: _async_return(
        SU.UnitState(found=True, active_state="active", main_pid=8888)
    )
    deps.occupants_fn = lambda proc_root="/proc", port=0, exclude_pid=None: _occupancy((peer_holder,))
    deps.probe_fn = lambda bind_host, bind_port, **kw: _probe(True)
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_LOST_RACE
    detail = json.loads(repo.only(OUTCOME_STARTED_LOST_RACE).detail)
    assert detail["peer_verified"] is True
    assert "alarm" not in rec.names()


async def test_lost_race_deactivating_is_not_benign():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        start_call=SU.StartCall(ok=False, refused_reason="already-exists"),
        unit_states=(SU.UnitState(found=True, active_state="deactivating", main_pid=7777),),
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY
    assert "alarm" in rec.names()


async def test_lost_race_ghost_is_not_benign():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        start_call=SU.StartCall(ok=False, refused_reason="already-exists"),
        unit_states=(SU.UnitState(found=False, fragment_path=None),),
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY


async def test_lost_race_raising_query_is_not_benign():
    repo, rec = RecordingRepo(), Recorder()

    async def raising_query(unit_name):
        raise RuntimeError("boom")

    deps = make_deps(
        rec,
        start_call=SU.StartCall(ok=False, refused_reason="already-exists"),
    )
    deps.query_state_fn = raising_query
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY
    detail = json.loads(repo.only(OUTCOME_START_FAILED_UNIT_BUSY).detail)
    assert any("query_error" in e for e in detail["collider_state_pre"])


# ── retry loop: fake start_fn fails N times then succeeds ───────────────────
async def test_retry_loop_fails_then_succeeds():
    repo, rec = RecordingRepo(), Recorder()
    # start_fn fails with already-exists twice, then succeeds
    calls = {"n": 0}

    async def start_fn(plan):
        calls["n"] += 1
        rec.add("start", plan.argv)
        if calls["n"] <= 2:
            return SU.StartCall(ok=False, refused_reason="already-exists", returncode=1, stderr="collision")
        return SU.StartCall(ok=True, returncode=0)

    deps = make_deps(
        rec,
        living_flags=(False, True),
        start_call=SU.StartCall(ok=True, returncode=0),
    )
    deps.start_fn = start_fn
    deps.query_state_fn = lambda unit_name: _async_return(SU.UnitState(found=True, active_state="active", main_pid=9999))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert calls["n"] == 3


async def _async_return(v):
    return v


async def test_retry_loop_exhausted_is_unit_busy_with_alarm_and_stderr():
    repo, rec = RecordingRepo(), Recorder()
    async def start_fn(plan):
        rec.add("start", plan.argv)
        return SU.StartCall(ok=False, refused_reason="already-exists", returncode=1, stderr="still busy")

    deps = make_deps(rec, living_flags=(False, True), unit_states=(SU.UnitState(found=True, active_state="active", main_pid=9999),))
    deps.start_fn = start_fn
    deps.query_state_fn = lambda unit_name: _async_return(SU.UnitState(found=True, active_state="active", main_pid=9999))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY
    detail = json.loads(repo.only(OUTCOME_START_FAILED_UNIT_BUSY).detail)
    assert "alarm" in rec.names()  # DD3 exhausted ⇒ alarm (discriminating: fails if policy flipped)
    assert any("still busy" in a.get("stderr", "") for a in detail["attempts"])
    assert detail["attempts"]


# ── DD5 start-pending ordering + roll_generation linkage ─────────────────────
async def test_start_pending_committed_before_start_and_carries_roll_generation():
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    occ = _occupancy((holder,))
    deps = make_deps(rec, living_flags=(False, True), occupancy=occ)
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    outcomes = repo.outcomes()
    assert OUTCOME_START_PENDING in outcomes
    # start-pending precedes started:ok
    assert outcomes.index(OUTCOME_START_PENDING) < outcomes.index(OUTCOME_STARTED_OK)
    # roll_generation on the terminal (cold start => None)
    terminal = repo.only(OUTCOME_STARTED_OK)
    detail = json.loads(terminal.detail)
    assert "roll_generation" in detail


async def test_roll_generation_links_kill_pending_to_terminal():
    repo, rec = RecordingRepo(), Recorder()
    old = _snapshot(pid=8888, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-old/ensemble-prod")
    fresh = _snapshot(pid=9998, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-new/ensemble-prod")
    deps = make_deps(
        rec,
        living_flags=(True, True),
        occupancy=[_occupancy((old,)), _occupancy((fresh,))],
        kingdom_release="v-new",
        version_by_pid={8888: ("different", "v-old"), 9998: ("same", "v-new")},
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    rows = repo.rows
    kp = next(r for _, r in rows if r.outcome == "kill-pending")
    sp = next(r for _, r in rows if r.outcome == OUTCOME_START_PENDING)
    term = next(r for _, r in rows if r.outcome == OUTCOME_STARTED_OK)
    rg_sp = json.loads(sp.detail)["roll_generation"]
    rg_term = json.loads(term.detail)["roll_generation"]
    assert rg_sp is not None
    assert rg_sp == rg_term


async def test_kill_pending_row_carries_its_own_id_as_roll_generation():
    """W7 residual: the kill-pending row's OWN detail links to its OWN id.

    The monitor's open-roll detection reads ``roll_generation`` off the newest
    row; without the stamp on the kill-pending row itself it falls back to the
    age window and may act MID-roll once the kill ladder outlives it.
    """
    repo, rec = RecordingRepo(), Recorder()
    old = _snapshot(pid=8888, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-old/ensemble-prod")
    deps = make_deps(
        rec,
        living_flags=(False, True),
        occupancy=_occupancy((old,)),
        kingdom_release="v-new",
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    kp = repo.only("kill-pending")
    detail = json.loads(kp.detail)
    assert detail["roll_generation"] == kp.id
    # The write-ahead contract is untouched: the row still precedes the signal.
    outcomes = repo.outcomes()
    assert outcomes.index("kill-pending") < outcomes.index("killed")


# ── DD4 port_holder aggregation ──────────────────────────────────────────────
def test_port_holder_one_summary_line_accurate_labels(tmp_path):
    # Build a fake /proc with two unreadable fd dirs (one EACCES, one vanished)
    # and one resolvable listener.
    import os
    root = tmp_path / "proc"
    (root / "net").mkdir(parents=True)
    # tcp table: one listener inode 12345
    (root / "net" / "tcp").write_text(
        "  sl  local_address rem_address   st tx_queue:rx_queue tr:tm->when retrnsmt   uid  timeout inode\n"
        "   0: 0100007F:4DA0 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 12345\n"
    )
    # pid 100: readable, holds the inode
    p100 = root / "100"
    (p100 / "fd").mkdir(parents=True)
    (p100 / "fd" / "3").symlink_to("/dev/null")  # placeholder; we'll patch fd links via monkey? instead use real socket link
    # Simpler: make fd link text "socket:[12345]"
    (p100 / "fd" / "3").unlink()
    os.symlink("socket:[12345]", p100 / "fd" / "3")
    # pid stat for starttime
    (p100 / "stat").write_text("100 (x) S 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22\n")
    # pid 200: unreadable fd dir (permission) — make fd a file so listdir raises? Use chmod 000
    p200 = root / "50"
    p200.mkdir()
    fd200 = p200 / "fd"
    fd200.mkdir()
    os.chmod(fd200, 0o000)
    # pid 300: vanished between listdir and read (fd dir missing)
    # (just don't create fd dir -> listdir raises FileNotFoundError)
    p300 = root / "60"
    p300.mkdir()

    import logging as _lg

    # Use pytest caplog via a manual logger capture
    logger = _lg.getLogger("daemon.services.port_holder")
    records = []
    h = _lg.Handler()
    h.emit = lambda r: records.append(r)
    logger.addHandler(h)
    logger.setLevel(_lg.DEBUG)

    holders = PH.find_listener_holders(str(root), port=19872, exclude_pid=999999)
    # restore perms for cleanup
    os.chmod(fd200 if False else root / "50" / "fd", 0o755)

    summary_recs = [r for r in records if "scan summary" in r.getMessage()]
    debug_recs = [r for r in records if "fd dir for pid" in r.getMessage()]
    # one summary line
    assert len(summary_recs) == 1
    msg = summary_recs[0].getMessage()
    assert "port=19872" in msg
    assert "unresolved_fd_dirs=2" in msg
    assert "inode_resolved=True" in msg
    # X6: the inode RESOLVED ⇒ the summary is DEBUG, never a WARNING (an
    # unreadable fd dir of an unrelated pid is not a failure — crying wolf on
    # every scan is what X6 removes).
    assert summary_recs[0].levelno == _lg.DEBUG
    assert not [
        r
        for r in records
        if r.levelno >= _lg.WARNING and "scan summary" in r.getMessage()
    ]
    # per-pid at DEBUG
    assert len(debug_recs) == 2
    # labels accurate
    assert "PermissionError" in msg or any("PermissionError" in r.getMessage() for r in debug_recs)
    logger.removeHandler(h)


def test_port_holder_unresolved_inode_summary_is_one_warning(tmp_path):
    """X6: the inode did NOT resolve ⇒ EXACTLY ONE WARNING summary line."""
    import logging as _lg
    import os

    root = tmp_path / "proc"
    (root / "net").mkdir(parents=True)
    # One listener inode — but NO process holds it (the inode stays unresolved).
    (root / "net" / "tcp").write_text(
        "  sl  local_address rem_address   st tx_queue:rx_queue tr:tm->when retrnsmt   uid  timeout inode\n"
        "   0: 0100007F:4DA0 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 12345\n"
    )
    # One pid whose fd dir is unreadable (the unresolved fd dir).
    pid_dir = root / "50"
    pid_dir.mkdir()
    fd_dir = pid_dir / "fd"
    fd_dir.mkdir()
    os.chmod(fd_dir, 0o000)

    logger = _lg.getLogger("daemon.services.port_holder")
    records = []
    h = _lg.Handler()
    h.emit = lambda r: records.append(r)
    logger.addHandler(h)
    logger.setLevel(_lg.DEBUG)
    try:
        PH.find_listener_holders(str(root), port=19872, exclude_pid=999999)
    finally:
        os.chmod(fd_dir, 0o755)
        logger.removeHandler(h)

    summary_recs = [r for r in records if "scan summary" in r.getMessage()]
    assert len(summary_recs) == 1
    assert summary_recs[0].levelno == _lg.WARNING
    msg = summary_recs[0].getMessage()
    assert "inode_resolved=False" in msg
    assert "port=19872" in msg


# F3 pin: cold START with an ACTIVE unit but MainPID=0 is NOT verified
async def test_cold_start_active_unit_mainpid_zero_is_unhealthy():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        living_flags=(False, True),
        unit_states=(SU.UnitState(found=True, active_state="active", main_pid=0),),
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_UNHEALTHY
    assert "alarm" in rec.names()
    detail = json.loads(repo.only(OUTCOME_STARTED_UNHEALTHY).detail)
    assert detail.get("replacement_verified") is False
async def test_start_pending_write_failure_start_proceeds_with_alarm_and_flag():
    repo, rec = RecordingRepo(), Recorder()

    class FailingStartPendingRepo(RecordingRepo):
        def commit_start_pending(self, row):
            raise RuntimeError("start-pending commit exploded")

    frepo = FailingStartPendingRepo()
    deps = make_deps(rec, living_flags=(False, True), unit_states=(SU.UnitState(found=True, active_state="active", main_pid=9999),))

    async def ok_start(plan):
        rec.add("start", plan.argv)
        return SU.StartCall(ok=True, returncode=0)

    deps.start_fn = ok_start
    result = await run_ensure(frepo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert "alarm" in rec.names()
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    # The alarm NAMES the write failure — not the successful row's own outcome.
    assert OUTCOME_START_PENDING_WRITE_FAILED in alarm_outcomes
    assert OUTCOME_START_PENDING not in alarm_outcomes
    detail = json.loads(frepo.only(OUTCOME_STARTED_OK).detail)
    assert detail.get("start_pending_committed") is False
def test_done_callback_normal_logs(caplog):
    import asyncio

    async def coro():
        return EN.EnsureResult("started:ok", detail={"x": 1})

    async def main():
        t = asyncio.ensure_future(coro())
        await t
        with caplog.at_level(logging.INFO, logger="daemon.satellites.ensure"):
            EN.ensure_task_done_callback(t, repo=None, alarm_fn=None, logger=logging.getLogger("daemon.satellites.ensure"))
        return t

    # F3: `asyncio.run` (not `asyncio.get_event_loop().run_until_complete`) —
    # on Python 3.14 `get_event_loop()` no longer creates a loop (RuntimeError).
    asyncio.run(main())
    assert any("terminal outcome=started:ok" in r.getMessage() for r in caplog.records)


def test_done_callback_exception_alarms_and_row():
    async def coro():
        raise RuntimeError("boom")

    async def main():
        t = asyncio.ensure_future(coro())
        try:
            await t
        except RuntimeError:
            pass
        alarms = []

        async def alarm_fn(outcome, detail):
            alarms.append((outcome, detail))

        repo = RecordingRepo()
        EN.ensure_task_done_callback(t, repo=repo, alarm_fn=alarm_fn, logger=logging.getLogger("daemon.satellites.ensure"), deployment_name="views")
        # allow scheduled task to run
        await asyncio.sleep(0.05)
        return alarms, repo

    # F3: `asyncio.run` (not `asyncio.get_event_loop().run_until_complete`) —
    # on Python 3.14 `get_event_loop()` no longer creates a loop (RuntimeError).
    alarms, repo = asyncio.run(main())
    assert any(a[0] == OUTCOME_ENSURE_EXCEPTION for a in alarms)
    assert any(r.outcome == OUTCOME_ENSURE_EXCEPTION for _, r in repo.rows) or repo.outcomes() == [OUTCOME_ENSURE_EXCEPTION]


def test_done_callback_cancelled_warns(caplog):
    async def coro():
        await asyncio.sleep(10)

    async def main():
        t = asyncio.ensure_future(coro())
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
        with caplog.at_level(logging.WARNING, logger="daemon.satellites.ensure"):
            EN.ensure_task_done_callback(t, repo=None, alarm_fn=None, logger=logging.getLogger("daemon.satellites.ensure"))
        return None

    # F3: `asyncio.run` (not `asyncio.get_event_loop().run_until_complete`) —
    # on Python 3.14 `get_event_loop()` no longer creates a loop (RuntimeError).
    asyncio.run(main())
    assert any("CANCELLED" in r.getMessage() for r in caplog.records)