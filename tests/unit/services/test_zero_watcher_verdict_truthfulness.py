"""Zero-watcher verdict TRUTHFULNESS pins (M1, 2026-12-02).

The PP1 zero-watcher WARN says — in as many words — "the terminal
report is NOT being delivered". That verdict was FALSE for a DUPLICATE
terminal carrier: an earlier carrier for the SAME work_id had already
delivered the report (the exactly-once watcher claim consumed the
row), so the later carrier legitimately found ZERO watchers.

LIVE PROOF (agents-ensemble v0.32.3, job 6642780f,
2026-12-02T01:14:28Z): the schedule-fire creator watch ARMED and
DELIVERED correctly — ``child_reports.py:7093`` (root_completed
fan-out) fired ``notify_watchers(work_id, "completed", …)`` at
01:14:28.33, the armed row was CAS-claimed (``work_notifier.py``) and
the ``[JOB_EVENT]`` reached the creator (events row 93016, message
c05a46f8; creator task 54385 completed 01:23:51). ~200ms LATER the
observer's JobItem finalize fired the SAME work with the mirror token
"settled" — the watcher row was already consumed, so
``get_watchers_for_job`` returned ``[]`` and BOTH PP1 sites emitted
"the terminal report is NOT being delivered" for a report that WAS
delivered.

WHAT THIS FILE PINS
-------------------

(a) the GENUINE zero-watcher terminal fire still emits EXACTLY ONE
    PP1 WARN carrying ``work_id[:8]``, ``status=<status>`` and the
    ``job_completed`` recovery pointer;
(b) a NON-TERMINAL fire still emits NO PP1 WARN;
(c) a DUPLICATE terminal carrier for an already-delivered work emits
    NO PP1 WARN — and the distinct record IS present;
(d) the distinct literal does NOT contain the pinned PP1 phrase
    (the pinned PP1 regexes must keep matching only the genuine
    delivery-gap WARN);
(e) a FAILED (compensated) enqueue does NOT mark the work delivered —
    a later carrier still warns honestly.

Plus the registry contract (bounded, oldest-evicted, read-only helper)
and the observer-outbox TWIN, which must consult the SAME registry and
take the SAME distinct path.

The PP1 contract itself is unchanged: the literal
``PP1 zero-watcher terminal fire`` must survive in BOTH
``daemon/services/work_notifier.py`` and
``daemon/services/job_feedback_observer.py`` (see
``tests/unit/services/test_log_noise_demotions.py`` and
``tests/job_queue/test_report_delivery_bug_family_pins.py``) — this
file re-asserts that so a future edit cannot buy truthfulness by
dropping the pinned literal.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine, event
from sqlmodel import Session, SQLModel

from daemon.repositories.instance.models import (
    Instance,
    InstanceStatus,
)
from daemon.repositories.job_queue.watcher_repository import (
    JobWatcherRepository,
)
from daemon.services import work_notifier as wn
from daemon.services.job_feedback_observer import (
    _log_zero_watcher_terminal_verdict,
)
from daemon.services.work_notifier import notify_work_watchers
from daemon.services.work_resolver import WorkRecord

_REPO_ROOT = Path(__file__).resolve().parents[3]
_NOTIFIER_SRC = _REPO_ROOT / "daemon" / "services" / "work_notifier.py"
_OBSERVER_SRC = _REPO_ROOT / "daemon" / "services" / "job_feedback_observer.py"

# The PINNED PP1 phrase (a TEST CONTRACT — see
# tests/job_queue/test_report_delivery_bug_family_pins.py and
# tests/unit/services/test_log_noise_demotions.py).
_PINNED_PP1_PHRASE = "PP1 zero-watcher terminal fire"
# The DISTINCT literal for a duplicate terminal carrier — must NEVER
# contain the pinned phrase.
_DISTINCT_PHRASE = "duplicate terminal carrier after delivery"


def _pp1_records(caplog) -> list[logging.LogRecord]:
    """Return the captured records carrying the pinned PP1 phrase."""
    return [
        r for r in caplog.records if _PINNED_PP1_PHRASE in r.getMessage()
    ]


def _distinct_records(caplog) -> list[logging.LogRecord]:
    """Return the captured records carrying the distinct literal."""
    return [
        r for r in caplog.records if _DISTINCT_PHRASE in r.getMessage()
    ]


# ── Fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _fresh_process_state():
    """Both process-local registries start (and end) EMPTY.

    The PP1 warn dedupe set and the delivered-work registry are
    process-global by design; a test that leaks either into the next
    one would silently change the verdict under test.
    """
    wn._PP1_ZERO_WATCHER_WARN_SEEN.clear()
    wn._WORK_DELIVERED_REGISTRY.clear()
    yield
    wn._PP1_ZERO_WATCHER_WARN_SEEN.clear()
    wn._WORK_DELIVERED_REGISTRY.clear()


@pytest.fixture
def notify_env(tmp_path):
    """A real watcher repository + a mocked resolver/instance manager.

    The watcher rows are REAL (SQLite) so the exactly-once CAS claim
    behaves exactly as in production — the duplicate-carrier shape
    depends on the claim DELETING the row.
    """
    db_path = tmp_path / "zero_watcher_verdict.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()

    SQLModel.metadata.create_all(engine)

    watcher_repo = JobWatcherRepository(engine)
    resolver = MagicMock()
    instance_manager = MagicMock()
    instance_manager.enqueue_message = AsyncMock(
        return_value=MagicMock(message_id="msg-zero-watcher-test"),
    )

    yield {
        "engine": engine,
        "watcher_repo": watcher_repo,
        "resolver": resolver,
        "instance_manager": instance_manager,
    }
    engine.dispose()


def _record(work_id: str, status: str = "completed") -> WorkRecord:
    """A synthetic task-kind work record for the mocked resolver."""
    return WorkRecord(
        work_id=work_id,
        kind="report",
        status=status,
        instance_id="inst-zero-watcher",
        project_id="test-project",
        agent_id="worker",
        result_summary="ok",
        error=None,
        created_at=datetime.now(timezone.utc),
        job_type=None,
        mission_liveness=None,
    )


def _seed_instance(env, instance_id: str) -> None:
    """Seed the instance row the ``job_watchers.instance_id`` FK needs."""
    with Session(env["engine"]) as db:
        db.add(
            Instance(
                instance_id=instance_id,
                agent_id="worker",
                agent_dir="agents/worker",
                status=InstanceStatus.RUNNING.value,
                project_id="test-project",
            )
        )
        db.commit()


def _arm_watch(env, work_id: str, instance_id: str) -> None:
    """Arm a watcher on ``work_id`` (the schedule-fire creator-watch
    shape: one armed row, one delivery).
    """
    _seed_instance(env, instance_id)
    env["watcher_repo"].add_watch(
        job_id=work_id, instance_id=instance_id,
    )


async def _fire(env, work_id: str, status: str) -> int:
    """Fire one terminal/non-terminal notification for ``work_id``."""
    env["resolver"].resolve_work = MagicMock(return_value=_record(work_id, status))
    return await notify_work_watchers(
        work_id,
        status,
        instance_manager=env["instance_manager"],
        work_resolver=env["resolver"],
        watcher_repo=env["watcher_repo"],
    )


# ── (a) the GENUINE zero-watcher terminal fire still warns ──────────────


class TestGenuineZeroWatcherVerdict:
    @pytest.mark.asyncio
    async def test_genuine_zero_watcher_terminal_warns_exactly_once(
        self, notify_env, caplog,
    ) -> None:
        """(a) A terminal fire with ZERO watchers and NO evidence of a
        prior delivery is a REAL gap → EXACTLY ONE PP1 WARN carrying
        work_id[:8], ``status=<status>`` and the ``job_completed``
        recovery pointer.
        """
        wid = "genuine-zero-watcher-work"
        with caplog.at_level(
            logging.WARNING, logger="daemon.services.work_notifier",
        ):
            notified = await _fire(notify_env, wid, "completed")

        assert notified == 0, (
            "the zero-watcher path must still return 0 — no one to "
            "notify (the VERDICT changed, the DELIVERY did not)"
        )
        pp1 = _pp1_records(caplog)
        assert len(pp1) == 1, (
            f"expected exactly 1 PP1 WARN for the genuine gap, got "
            f"{len(pp1)}: {[r.getMessage() for r in caplog.records]}"
        )
        msg = pp1[0].getMessage()
        assert wid[:8] in msg, (
            f"PP1 WARN must carry work_id[:8] ({wid[:8]!r}): {msg!r}"
        )
        assert "status=completed" in msg, (
            f"PP1 WARN must carry the status pointer: {msg!r}"
        )
        assert "job_completed" in msg, (
            f"PP1 WARN must carry the durable job_completed event-row "
            f"pointer: {msg!r}"
        )
        assert wn.was_work_delivered(wid) is False, (
            "a zero-watcher fire delivers NOTHING — the work must NOT "
            "be marked as delivered"
        )

    @pytest.mark.asyncio
    async def test_non_terminal_zero_watcher_does_not_warn(
        self, notify_env, caplog,
    ) -> None:
        """(b) A NON-TERMINAL fire with zero watchers is the expected
        wait state — NO PP1 WARN.
        """
        wid = "non-terminal-zero-watcher-work"
        with caplog.at_level(
            logging.WARNING, logger="daemon.services.work_notifier",
        ):
            notified = await _fire(notify_env, wid, "in_progress")

        assert notified == 0
        assert _pp1_records(caplog) == [], (
            "the PP1 WARN must NOT fire for non-terminal statuses; got "
            f"{[r.getMessage() for r in _pp1_records(caplog)]}"
        )


# ── (c)/(d) the DUPLICATE terminal carrier takes the distinct path ──────


class TestDuplicateTerminalCarrier:
    @pytest.mark.asyncio
    async def test_duplicate_carrier_emits_no_pp1_warn(
        self, notify_env, caplog,
    ) -> None:
        """(c) The live incident shape: carrier #1 DELIVERS (the row is
        CAS-claimed), carrier #2 (mirror token) finds ZERO watchers.
        The second carrier must NOT emit the PP1 "not being delivered"
        verdict — the report WAS delivered.
        """
        wid = "duplicate-carrier-work"
        inst = "inst-watcher-duplicate"
        _arm_watch(notify_env, wid, inst)

        with caplog.at_level(
            logging.INFO, logger="daemon.services.work_notifier",
        ):
            first = await _fire(notify_env, wid, "completed")
            assert first == 1, (
                "carrier #1 must deliver to the armed watcher "
                "(the exactly-once claim owns the row)"
            )
            assert wn.was_work_delivered(wid) is True, (
                "a SUCCESSFUL enqueue must mark the work delivered"
            )
            # The claim consumed the row — the second carrier finds none.
            assert notify_env["watcher_repo"].get_watchers_for_job(wid) == []

            second = await _fire(notify_env, wid, "settled")

        assert second == 0
        assert _pp1_records(caplog) == [], (
            "a DUPLICATE terminal carrier must NOT emit the PP1 "
            "'the terminal report is NOT being delivered' verdict — "
            f"the report WAS delivered; got "
            f"{[r.getMessage() for r in _pp1_records(caplog)]}"
        )
        distinct = _distinct_records(caplog)
        assert len(distinct) == 1, (
            "the duplicate carrier must emit the DISTINCT record; got "
            f"{[r.getMessage() for r in caplog.records]}"
        )
        msg = distinct[0].getMessage()
        assert wid[:8] in msg, (
            f"the distinct record must name work_id[:8] ({wid[:8]!r}): "
            f"{msg!r}"
        )
        assert "status=settled" in msg, (
            f"the distinct record must name the status: {msg!r}"
        )

    @pytest.mark.asyncio
    async def test_distinct_literal_does_not_contain_pinned_pp1_phrase(
        self, notify_env, caplog,
    ) -> None:
        """(d) The distinct literal must NOT match the pinned PP1
        regexes — the pinned phrase keeps matching ONLY the genuine
        delivery-gap WARN.
        """
        wid = "distinct-literal-work"
        inst = "inst-watcher-distinct"
        _arm_watch(notify_env, wid, inst)

        with caplog.at_level(
            logging.INFO, logger="daemon.services.work_notifier",
        ):
            await _fire(notify_env, wid, "completed")
            await _fire(notify_env, wid, "settled")

        distinct = _distinct_records(caplog)
        assert distinct, "the distinct record must be present"
        for record in distinct:
            message = record.getMessage()
            assert _PINNED_PP1_PHRASE not in message, (
                "the distinct record must NOT contain the pinned PP1 "
                f"phrase: {message!r}"
            )
            assert re.search(
                re.escape(_PINNED_PP1_PHRASE), message,
            ) is None, (
                f"the distinct record must not match the pinned PP1 "
                f"regex: {message!r}"
            )

    def test_distinct_literal_in_both_sources_avoids_the_pp1_phrase(
        self,
    ) -> None:
        """(d, source level) Both files carry the distinct literal, and
        no line carrying it contains the pinned PP1 phrase.
        """
        for path in (_NOTIFIER_SRC, _OBSERVER_SRC):
            lines = [
                line
                for line in path.read_text(encoding="utf-8").splitlines()
                if _DISTINCT_PHRASE in line
            ]
            assert lines, (
                f"{path.name} must carry the distinct literal "
                f"{_DISTINCT_PHRASE!r}"
            )
            for line in lines:
                assert _PINNED_PP1_PHRASE not in line, (
                    f"{path.name}: the distinct literal line must not "
                    f"contain the pinned PP1 phrase: {line!r}"
                )

    def test_pinned_pp1_literal_survives_in_both_sources(self) -> None:
        """The pinned PP1 contract is UNCHANGED: the literal survives in
        BOTH files (the pinned PP1 WARN is still the genuine-gap
        signal).
        """
        for path in (_NOTIFIER_SRC, _OBSERVER_SRC):
            src = path.read_text(encoding="utf-8")
            assert re.search(
                re.escape(_PINNED_PP1_PHRASE), src,
            ), (
                f"{path.name} must still carry the pinned PP1 literal "
                f"{_PINNED_PP1_PHRASE!r}"
            )


# ── (e) a FAILED (compensated) enqueue does NOT mark the work delivered ─


class TestFailedEnqueueDoesNotMarkDelivered:
    @pytest.mark.asyncio
    async def test_failed_enqueue_leaves_work_unmarked(
        self, notify_env, caplog, monkeypatch,
    ) -> None:
        """(e) The enqueue THREW → the S15 compensation puts the row
        BACK → the work was NEVER delivered → the registry must NOT
        mark it. A later carrier that finds zero watchers still warns
        honestly.
        """
        wid = "failed-enqueue-work"
        inst = "inst-watcher-failed"
        _arm_watch(notify_env, wid, inst)
        notify_env["instance_manager"].enqueue_message = AsyncMock(
            side_effect=RuntimeError("enqueue boom"),
        )

        with caplog.at_level(
            logging.INFO, logger="daemon.services.work_notifier",
        ):
            notified = await _fire(notify_env, wid, "completed")

        assert notified == 0, "a failed enqueue notifies nobody"
        assert wn.was_work_delivered(wid) is False, (
            "a FAILED enqueue must NOT mark the work delivered — the "
            "compensated row may still be delivered by a later carrier"
        )
        # The compensation restored the row (at-least-once contract).
        restored = notify_env["watcher_repo"].get_watchers_for_job(wid)
        assert len(restored) == 1, (
            "the S15 compensation must put the claimed row back: "
            f"got {restored!r}"
        )

        # The row is lost again (the compensation UPSERT itself failed
        # in production) → the later carrier finds ZERO watchers and
        # MUST still warn: there is no evidence of a delivery.
        notify_env["watcher_repo"].remove_watch(wid, inst)
        with caplog.at_level(
            logging.WARNING, logger="daemon.services.work_notifier",
        ):
            await _fire(notify_env, wid, "completed")

        pp1 = _pp1_records(caplog)
        assert len(pp1) == 1, (
            "after a FAILED enqueue a later zero-watcher carrier MUST "
            "still emit the PP1 WARN (the work was never delivered); "
            f"got {[r.getMessage() for r in caplog.records]}"
        )
        assert wid[:8] in pp1[0].getMessage()

    @pytest.mark.asyncio
    async def test_failed_enqueue_and_failed_compensation_still_warns(
        self, notify_env, caplog, monkeypatch,
    ) -> None:
        """(e, stronger) The enqueue threw AND the compensation UPSERT
        threw → the row is DROPPED → the later carrier finds ZERO
        watchers → it MUST warn (genuine gap, no delivery evidence).
        """
        wid = "failed-enqueue-and-compensation-work"
        inst = "inst-watcher-failed-both"
        _arm_watch(notify_env, wid, inst)
        notify_env["instance_manager"].enqueue_message = AsyncMock(
            side_effect=RuntimeError("enqueue boom"),
        )

        def _boom(*_args, **_kwargs):
            raise RuntimeError("compensation boom")

        monkeypatch.setattr(
            notify_env["watcher_repo"], "add_watch", _boom,
        )

        with caplog.at_level(
            logging.INFO, logger="daemon.services.work_notifier",
        ):
            await _fire(notify_env, wid, "completed")
            assert wn.was_work_delivered(wid) is False
            assert notify_env["watcher_repo"].get_watchers_for_job(wid) == []
            await _fire(notify_env, wid, "completed")

        pp1 = _pp1_records(caplog)
        assert len(pp1) == 1, (
            "the later carrier MUST warn: nothing was delivered and the "
            f"row is gone; got {[r.getMessage() for r in caplog.records]}"
        )
        assert _distinct_records(caplog) == [], (
            "a work that was NEVER delivered must not take the "
            "duplicate-carrier path"
        )

    @pytest.mark.asyncio
    async def test_non_terminal_delivery_does_not_mark_delivered(
        self, notify_env,
    ) -> None:
        """A NON-TERMINAL fan-out does not consume the watcher row, so
        the eventual terminal carrier still owns the delivery — it
        must NOT be masked by a premature "delivered" mark.
        """
        wid = "progress-then-terminal-work"
        inst = "inst-watcher-progress"
        _arm_watch(notify_env, wid, inst)

        notified = await _fire(notify_env, wid, "in_progress")
        assert notified == 1, "the progress fan-out delivers to the watcher"
        assert wn.was_work_delivered(wid) is False, (
            "a non-terminal delivery must NOT mark the work delivered — "
            "the terminal carrier still owns the delivery"
        )
        # The row survives the progress fan-out (no claim on non-terminal).
        assert len(
            notify_env["watcher_repo"].get_watchers_for_job(wid)
        ) == 1


# ── the registry contract ───────────────────────────────────────────────


class TestDeliveredWorkRegistry:
    def test_registry_is_bounded_oldest_evicted(self) -> None:
        """The registry is bounded: the OLDEST entry is evicted first
        (a pathological flood cannot grow it without limit).
        """
        cap = wn._WORK_DELIVERED_REGISTRY_CAP
        for i in range(cap + 10):
            wn._mark_work_delivered(f"work-{i}")
        assert len(wn._WORK_DELIVERED_REGISTRY) == cap
        assert wn.was_work_delivered("work-0") is False, (
            "the oldest entry must be evicted first"
        )
        assert wn.was_work_delivered(f"work-{cap + 9}") is True

    def test_helper_reports_unknown_and_empty_work_ids(self) -> None:
        assert wn.was_work_delivered("never-delivered") is False
        assert wn.was_work_delivered(None) is False
        assert wn.was_work_delivered("") is False

    def test_marking_is_idempotent_and_refreshes_recency(self) -> None:
        wn._mark_work_delivered("work-a")
        wn._mark_work_delivered("work-a")
        assert len(wn._WORK_DELIVERED_REGISTRY) == 1
        assert wn.was_work_delivered("work-a") is True


# ── the observer-outbox TWIN ────────────────────────────────────────────


class TestObserverTwin:
    def test_twin_consults_the_same_registry(self) -> None:
        """The twin imports the SAME helper the notifier uses (the
        observer module imports it lazily to keep the module-load
        graph acyclic).
        """
        src = _OBSERVER_SRC.read_text(encoding="utf-8")
        assert "was_work_delivered" in src, (
            "the observer twin must consult the delivered-work registry"
        )
        assert (
            "from daemon.services.work_notifier import was_work_delivered"
            in src
        ), (
            "the observer twin must import the SAME helper the notifier "
            "exposes (daemon.services.work_notifier.was_work_delivered)"
        )

    def test_twin_warns_for_a_genuine_gap(self, caplog) -> None:
        """The twin's GENUINE case is unchanged: a zero-watcher terminal
        fire with NO delivery evidence still emits the PP1 WARN with
        the required substrings.
        """
        wid = "observer-genuine-gap"
        with caplog.at_level(
            logging.WARNING, logger="daemon.services.job_feedback_observer",
        ):
            _log_zero_watcher_terminal_verdict(
                work_id=wid, status="settled", terminal_status="completed",
            )
        pp1 = _pp1_records(caplog)
        assert len(pp1) == 1, (
            f"expected exactly 1 PP1 WARN from the observer twin, got "
            f"{len(pp1)}: {[r.getMessage() for r in caplog.records]}"
        )
        msg = pp1[0].getMessage()
        assert wid[:8] in msg
        assert "status=settled" in msg
        # The observer twin's WARN points at the durable event row with
        # the upper-case JOB_COMPLETED token (the notifier site uses
        # the lower-case ``job_completed``); the check is
        # case-insensitive so both spellings pin the same contract.
        assert "job_completed" in msg.lower(), (
            f"the twin's WARN must point at the durable event row: {msg!r}"
        )

    def test_twin_takes_the_distinct_path_after_delivery(
        self, caplog,
    ) -> None:
        """(c)/(d) The twin consults the SAME registry: after a
        delivery, the twin emits the DISTINCT record and NO PP1 WARN.
        """
        wid = "observer-duplicate-carrier"
        wn._mark_work_delivered(wid)
        with caplog.at_level(
            logging.INFO, logger="daemon.services.job_feedback_observer",
        ):
            _log_zero_watcher_terminal_verdict(
                work_id=wid, status="settled", terminal_status="completed",
            )
        assert _pp1_records(caplog) == [], (
            "the twin must NOT emit the PP1 verdict for a duplicate "
            "carrier; got "
            f"{[r.getMessage() for r in _pp1_records(caplog)]}"
        )
        distinct = _distinct_records(caplog)
        assert len(distinct) == 1, (
            "the twin must emit the DISTINCT record; got "
            f"{[r.getMessage() for r in caplog.records]}"
        )
        msg = distinct[0].getMessage()
        assert _PINNED_PP1_PHRASE not in msg
        assert wid[:8] in msg
        assert "status=settled" in msg
