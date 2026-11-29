"""Seam C / C-5 — the OBSERVED-row dedup, the honest counts and the
lane-owned RETENTION (AC-C31 / n-b).

Written from the PLAN (``seam-c-d3-husk-recovery-lane.md`` §11.7
AC-C31 and proof (18) of the test-strategy brief; legs M-C40 / M-C41).

* **(a) dedup** — the same fixture ticked 3× with an UNCHANGED
  classification ⇒ exactly ONE ``observed`` row for that
  ``(instance, classification)`` per ``boot_id``; the observe-mode
  ``refused:act-switch`` twin is suppressed with it.
* **(b) change** — a classification change ⇒ a NEW ``observed`` row.
* **(c) new boot** — a different ``boot_id`` ⇒ the row is written again,
  exactly once.
* **(d) attempts are NEVER deduped** — three ``refused:race`` tries ⇒
  THREE rows.
* **(e) honest counts** — the digest is computed over the tick's own
  candidates (and the latest-observed-per-instance view), NEVER over raw
  ``observed`` row counts.
* **(f) retention** — ``kind='observed'`` rows older than
  ``OBSERVED_RETENTION_DAYS`` are deleted in batches of at most
  ``OBSERVED_PRUNE_BATCH`` per tick, at most once per
  ``OBSERVED_PRUNE_INTERVAL_S``; act / refusal / loss rows are NEVER
  deleted by the lane.
"""

from __future__ import annotations

import asyncio
import os
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session
from sqlmodel.pool import StaticPool

from daemon.repositories.husk_recovery.models import HuskRecoveryLedger
from daemon.repositories.husk_recovery.repository import HuskRecoveryLedgerRepository
from daemon.services import husk_recovery as lane

_BOOT_A = "boot-aaaa"
_BOOT_B = "boot-bbbb"


def _ledger_engine():
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    HuskRecoveryLedger.__table__.create(engine)
    return engine


class _Loop:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(
            target=self._run, daemon=True, name="husk-c5-dedup-loop"
        )
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def stop(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)


@pytest.fixture()
def ledger_engine():
    return _ledger_engine()


@pytest.fixture()
def loop_():
    lp = _Loop()
    try:
        yield lp
    finally:
        lp.stop()


class _Repo:
    def __init__(self, rows):
        self.rows = list(rows)
        self.calls = 0

    def find_terminal_task_on_non_terminal_instances(self, limit=200):
        self.calls += 1
        return list(self.rows)


class _Manager:
    def __init__(self, rows, engine):
        self.engine = engine
        self.task_repository = None
        self._task_repository = _Repo(rows)
        self.terminated = []

    async def terminate_instance(self, instance_id, **kwargs):
        self.terminated.append({"instance_id": instance_id, **kwargs})
        return True


def _row(*, instance_id="inst-1", instance_status="running", task_status="failed"):
    return {
        "instance_id": instance_id,
        "instance_status": instance_status,
        "parent_id": None,
        "metadata": {},
        "task_id": f"task-{instance_id}",
        "work_id": f"work-{instance_id}",
        "task_status": task_status,
        "task_terminal_at": "2026-11-28T01:01:58+00:00",
    }


def _tick(manager, loop_, mode="observe", terminalize=False):
    old_mode = os.environ.get(lane.MODE_ENV)
    old_term = os.environ.get(lane.ACT_ENV["terminalize"])
    os.environ[lane.MODE_ENV] = mode
    if terminalize:
        os.environ[lane.ACT_ENV["terminalize"]] = "1"
    else:
        os.environ.pop(lane.ACT_ENV["terminalize"], None)
    try:
        executor = lane.build_husk_recovery_executor(
            main_loop=loop_.loop, manager=manager
        )
        return executor()
    finally:
        if old_mode is None:
            os.environ.pop(lane.MODE_ENV, None)
        else:
            os.environ[lane.MODE_ENV] = old_mode
        if old_term is None:
            os.environ.pop(lane.ACT_ENV["terminalize"], None)
        else:
            os.environ[lane.ACT_ENV["terminalize"]] = old_term


def _rows(engine, kind=None):
    with Session(engine) as session:
        result = session.query(HuskRecoveryLedger).all()
    if kind is None:
        return list(result)
    return [r for r in result if r.kind == kind]


# ── (a) dedup ────────────────────────────────────────────────────────────


def test_ac_c31a_the_same_fixture_ticked_three_times_writes_one_observed_row(
    ledger_engine, loop_, monkeypatch
):
    """AC-C31(a): ONE ``observed`` row per (instance, classification, boot)."""
    monkeypatch.setattr(lane, "_LANE_BOOT_ID", _BOOT_A)
    monkeypatch.setattr(lane, "_LAST_OBSERVED_PRUNE_MONOTONIC", 0.0)
    manager = _Manager([_row()], ledger_engine)
    for _ in range(3):
        _tick(manager, loop_)
    observed = _rows(ledger_engine, "observed")
    assert len(observed) == 1
    assert observed[0].instance_id == "inst-1"
    assert observed[0].classification == "ZOMBIE_TERMINALIZE_TO_MATCH"
    assert observed[0].boot_id == _BOOT_A


def test_ac_c31a_the_observe_mode_twin_is_suppressed_with_the_observed_row(
    ledger_engine, loop_, monkeypatch
):
    """AC-C31(a): the ``refused:act-switch`` twin rides the observed row."""
    monkeypatch.setattr(lane, "_LANE_BOOT_ID", _BOOT_A)
    monkeypatch.setattr(lane, "_LAST_OBSERVED_PRUNE_MONOTONIC", 0.0)
    manager = _Manager([_row()], ledger_engine)
    for _ in range(3):
        _tick(manager, loop_)
    refused = _rows(ledger_engine, "refused")
    assert len(refused) == 1, (
        "the act-switch twin must be suppressed with the observed row"
    )
    assert refused[0].rule == "act-switch"


# ── (b) a classification change ─────────────────────────────────────────


def test_ac_c31b_a_classification_change_writes_a_new_observed_row(
    ledger_engine, loop_, monkeypatch
):
    """AC-C31(b): a changed classification ⇒ a NEW ``observed`` row."""
    monkeypatch.setattr(lane, "_LANE_BOOT_ID", _BOOT_A)
    monkeypatch.setattr(lane, "_LAST_OBSERVED_PRUNE_MONOTONIC", 0.0)
    manager = _Manager([_row()], ledger_engine)
    _tick(manager, loop_)
    # The same instance, a different classification (``idle`` ⇒ suspect).
    manager._task_repository.rows = [_row(instance_status="idle")]
    _tick(manager, loop_)
    observed = _rows(ledger_engine, "observed")
    assert len(observed) == 2
    assert {r.classification for r in observed} == {
        "ZOMBIE_TERMINALIZE_TO_MATCH",
        "ZOMBIE_IDLE_SUSPECTED",
    }


# ── (c) a new boot ──────────────────────────────────────────────────────


def test_ac_c31c_a_new_boot_id_writes_the_row_again_exactly_once(
    ledger_engine, loop_, monkeypatch
):
    """AC-C31(c): a different ``boot_id`` ⇒ written again, exactly once."""
    monkeypatch.setattr(lane, "_LAST_OBSERVED_PRUNE_MONOTONIC", 0.0)
    manager = _Manager([_row()], ledger_engine)
    monkeypatch.setattr(lane, "_LANE_BOOT_ID", _BOOT_A)
    _tick(manager, loop_)
    monkeypatch.setattr(lane, "_LANE_BOOT_ID", _BOOT_B)
    _tick(manager, loop_)
    _tick(manager, loop_)
    observed = _rows(ledger_engine, "observed")
    assert len(observed) == 2
    assert {r.boot_id for r in observed} == {_BOOT_A, _BOOT_B}


# ── (d) attempts are never deduped ──────────────────────────────────────


def test_ac_c31d_three_refused_tries_write_three_rows(
    ledger_engine, loop_, monkeypatch
):
    """AC-C31(d): every attempt is its own row — never deduped."""
    monkeypatch.setattr(lane, "_LANE_BOOT_ID", _BOOT_A)
    monkeypatch.setattr(lane, "_LAST_OBSERVED_PRUNE_MONOTONIC", 0.0)

    class _Racing(_Manager):
        async def terminate_instance(self, instance_id, **kwargs):
            self.terminated.append({"instance_id": instance_id, **kwargs})
            return False  # the conditional transition lost the race

    manager = _Racing([_row()], ledger_engine)
    for _ in range(3):
        _tick(manager, loop_, mode="act", terminalize=True)
    refused = _rows(ledger_engine, "refused")
    assert len(refused) == 3
    assert all(r.rule == "race" for r in refused)


# ── (e) honest counts ───────────────────────────────────────────────────


def test_ac_c31e_the_digest_counts_the_tick_candidates_not_the_raw_rows(
    ledger_engine, loop_, monkeypatch
):
    """AC-C31(e): the dedup must NOT shrink the reported population."""
    monkeypatch.setattr(lane, "_LANE_BOOT_ID", _BOOT_A)
    monkeypatch.setattr(lane, "_LAST_OBSERVED_PRUNE_MONOTONIC", 0.0)
    manager = _Manager([_row()], ledger_engine)
    digest = _tick(manager, loop_)
    assert digest["scanned"] == 1
    assert digest["by_class"]["ZOMBIE_TERMINALIZE_TO_MATCH"] == 1
    # Only ONE observed row exists, but the population reported is the
    # tick's own candidate — not the raw row count.
    assert len(_rows(ledger_engine, "observed")) == 1
    assert digest["scanned"] == 1


# ── (f) retention ───────────────────────────────────────────────────────


def _seed(engine, *, kind, created_at, rule=None, instance_id="inst-1"):
    with Session(engine) as session:
        session.add(
            HuskRecoveryLedger(
                kind=kind,
                instance_id=instance_id,
                classification=None if kind != "observed" else "AMBIGUOUS_SURFACE",
                rule=rule,
                actor="husk-recovery",
                outcome="refused" if kind == "refused" else None,
                created_at=created_at,
            )
        )
        session.commit()


def _old(days=40):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def test_ac_c31f_the_prune_deletes_only_observed_rows(ledger_engine):
    """AC-C31(f): the audit trail is NEVER pruned by the lane."""
    repo = HuskRecoveryLedgerRepository(ledger_engine)
    _seed(ledger_engine, kind="observed", created_at=_old())
    _seed(ledger_engine, kind="refused", created_at=_old(), rule="race")
    _seed(ledger_engine, kind="terminalized", created_at=_old())
    _seed(ledger_engine, kind="loss", created_at=_old(), instance_id="inst-2")
    deleted = lane.prune_observed(repo)
    assert deleted == 1
    kinds = sorted(r.kind for r in _rows(ledger_engine))
    assert kinds == ["loss", "refused", "terminalized"]


def test_ac_c31f_the_prune_is_bounded_by_the_batch_size(ledger_engine):
    """AC-C31(f): at most ``OBSERVED_PRUNE_BATCH`` rows per tick."""
    repo = HuskRecoveryLedgerRepository(ledger_engine)
    for index in range(lane.OBSERVED_PRUNE_BATCH + 7):
        _seed(
            ledger_engine,
            kind="observed",
            created_at=_old(),
            instance_id=f"inst-{index:05d}",
        )
    deleted = lane.prune_observed(repo)
    assert deleted == lane.OBSERVED_PRUNE_BATCH, (
        "the lane must delete at most OBSERVED_PRUNE_BATCH rows per tick"
    )
    remaining = len(_rows(ledger_engine, "observed"))
    assert remaining == 7


def test_ac_c31f_the_prune_runs_at_most_once_per_interval(
    ledger_engine, loop_, monkeypatch
):
    """AC-C31(f): at most once per ``OBSERVED_PRUNE_INTERVAL_S``."""
    monkeypatch.setattr(lane, "_LANE_BOOT_ID", _BOOT_A)
    monkeypatch.setattr(lane, "_LAST_OBSERVED_PRUNE_MONOTONIC", 0.0)
    _seed(ledger_engine, kind="observed", created_at=_old(), instance_id="inst-old")
    manager = _Manager([_row()], ledger_engine)
    _tick(manager, loop_)
    assert "inst-old" not in {r.instance_id for r in _rows(ledger_engine, "observed")}, (
        "the first tick after boot prunes"
    )
    _seed(ledger_engine, kind="observed", created_at=_old(), instance_id="inst-old2")
    _tick(manager, loop_)
    assert "inst-old2" in {r.instance_id for r in _rows(ledger_engine, "observed")}, (
        "the second tick inside the interval must NOT prune again"
    )
