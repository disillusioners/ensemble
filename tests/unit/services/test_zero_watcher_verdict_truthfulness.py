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

THE TWO RAILS THIS FILE PINS
----------------------------

(1) THE RAIL — "failure visibility is NEVER reduced". The delivered
    bookkeeping is per (work_id, watcher_instance_id): the CLAIMED
    watcher set (from the CAS claim) and the DELIVERED set (successful
    enqueues only). The work counts as DELIVERED only when EVERY
    claimed watcher was delivered. A PARTIAL delivery (one watcher
    enqueued, another failed + compensated) is NOT a delivery — the
    owed watcher keeps the gap visible at the NEXT terminal carrier.

(2) THE SINGLE-WITNESS RULE — the NOTIFIER owns the verdict. It
    records its verdict per work ("warned" / "duplicate"); the
    observer-outbox twin consults it and emits NOTHING when the
    notifier already spoke. The twin keeps its WARN only as the
    FALLBACK for "notify returned 0 without a verdict".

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
    a later carrier still warns honestly;
(f) a PARTIAL delivery still warns at the NEXT terminal carrier;
(g) a DELIVERED work emits NO PP1 WARN at either site;
(h) a genuinely undelivered work warns EXACTLY ONCE across the
    notifier AND the observer twin;
(i) the twin's FALLBACK case still warns — exactly once.

Plus the ledger contract (per-(work,watcher) sets, bounded,
oldest-evicted) and the observer-outbox TWIN, which must consult the
SAME verdict and take the SAME path.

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

    The PP1 warn dedupe set and the per-work delivery ledger are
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


def _failing_enqueue(fail_instance_id: str):
    """An ``enqueue_message`` side effect that fails for ONE watcher."""

    def _side_effect(instance_id=None, message=None, source=None):
        if instance_id == fail_instance_id:
            raise RuntimeError("enqueue boom")
        return MagicMock(message_id="msg-ok")

    return _side_effect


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
        # SINGLE-WITNESS: the notifier recorded its verdict, so the
        # observer twin stays silent for this work_id.
        assert wn.work_verdict(wid) == "warned"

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
        assert wn.work_verdict(wid) is None, (
            "a non-terminal fire produces NO verdict at all"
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
                "a FULL delivery (every claimed watcher enqueued) must "
                "mark the work delivered"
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
        assert wn.work_verdict(wid) == "duplicate", (
            "the notifier owns the verdict — the twin must consult it"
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
        """(d, source level) The NOTIFIER carries the distinct literal
        (it owns the verdict), and no line carrying it — in ANY file —
        contains the pinned PP1 phrase. The observer twin does NOT emit
        a distinct record at all (single-witness rule).
        """
        notifier_lines = [
            line
            for line in _NOTIFIER_SRC.read_text(
                encoding="utf-8"
            ).splitlines()
            if _DISTINCT_PHRASE in line
        ]
        assert notifier_lines, (
            "work_notifier.py must carry the distinct literal "
            f"{_DISTINCT_PHRASE!r}"
        )
        for path in (_NOTIFIER_SRC, _OBSERVER_SRC):
            lines = [
                line
                for line in path.read_text(encoding="utf-8").splitlines()
                if _DISTINCT_PHRASE in line
            ]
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
        self, notify_env, caplog,
    ) -> None:
        """(e) The enqueue THREW → the S15 compensation puts the row
        BACK → the work was NEVER delivered → the ledger must NOT mark
        it delivered. A later carrier that finds zero watchers still
        warns honestly.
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
        assert wn.undelivered_watcher_count(wid) == 1, (
            "the claimed-but-undelivered watcher must stay ON THE BOOKS "
            "— the gap is not reduced by the compensation"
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
        assert wn.undelivered_watcher_count(wid) == 0
        # The row survives the progress fan-out (no claim on non-terminal).
        assert len(
            notify_env["watcher_repo"].get_watchers_for_job(wid)
        ) == 1


# ── (f) the RAIL: a PARTIAL delivery still warns at the NEXT carrier ──


class TestPartialDeliveryKeepsTheGapVisible:
    @pytest.mark.asyncio
    async def test_partial_delivery_still_warns_at_the_next_carrier(
        self, notify_env, caplog,
    ) -> None:
        """(f) THE RAIL: one watcher was enqueued, a second failed and
        was compensated. The work is NOT delivered — the owed watcher
        is still missing the report — so the NEXT terminal carrier
        must STILL emit the PP1 WARN (naming the undelivered count)
        instead of re-labelling the carrier a duplicate.
        """
        wid = "partial-delivery-work"
        ok_inst = "inst-watcher-partial-ok"
        fail_inst = "inst-watcher-partial-fail"
        _arm_watch(notify_env, wid, ok_inst)
        _arm_watch(notify_env, wid, fail_inst)
        notify_env["instance_manager"].enqueue_message = AsyncMock(
            side_effect=_failing_enqueue(fail_inst),
        )

        with caplog.at_level(
            logging.INFO, logger="daemon.services.work_notifier",
        ):
            first = await _fire(notify_env, wid, "completed")
            assert first == 1, (
                "one watcher was enqueued — the other failed"
            )
            assert wn.was_work_delivered(wid) is False, (
                "a PARTIAL delivery must NOT count as delivered"
            )
            assert wn.undelivered_watcher_count(wid) == 1, (
                "the failed watcher must stay on the books as owed"
            )
            # The compensation put the failed watcher's row back.
            assert len(
                notify_env["watcher_repo"].get_watchers_for_job(wid)
            ) == 1

            second = await _fire(notify_env, wid, "completed")

        assert second == 0
        pp1 = _pp1_records(caplog)
        assert len(pp1) == 1, (
            "the NEXT terminal carrier MUST still emit the PP1 WARN — "
            "a genuine gap never goes silent; got "
            f"{[r.getMessage() for r in caplog.records]}"
        )
        msg = pp1[0].getMessage()
        assert wid[:8] in msg
        assert "undelivered_watchers=1" in msg, (
            "the WARN must name the undelivered-watcher count: " f"{msg!r}"
        )
        assert _distinct_records(caplog) == [], (
            "a PARTIAL delivery must never take the duplicate-carrier "
            "path — that is exactly the silent-gap regression"
        )


# ── (g)/(h)/(i) the single-witness rule across both sites ───────────────


class TestSingleWitnessAcrossBothSites:
    @pytest.mark.asyncio
    async def test_delivered_work_has_no_pp1_warn_at_either_site(
        self, notify_env, caplog,
    ) -> None:
        """(g) A DELIVERED work emits NO PP1 WARN at either site — the
        notifier's distinct INFO is the only line, and the observer
        twin stays silent (the notifier owns the verdict).
        """
        wid = "delivered-no-warn-work"
        inst = "inst-watcher-delivered"
        _arm_watch(notify_env, wid, inst)

        with caplog.at_level(
            logging.INFO, logger="daemon.services.work_notifier",
        ):
            await _fire(notify_env, wid, "completed")
            await _fire(notify_env, wid, "settled")
            # The observer twin for the same work_id.
            _log_zero_watcher_terminal_verdict(
                work_id=wid, status="settled", terminal_status="completed",
            )

        assert _pp1_records(caplog) == [], (
            "a DELIVERED work must NOT emit a PP1 WARN at either site; "
            f"got {[r.getMessage() for r in _pp1_records(caplog)]}"
        )
        assert len(_distinct_records(caplog)) == 1, (
            "the notifier's ONE distinct INFO is the whole story"
        )

    @pytest.mark.asyncio
    async def test_genuinely_undelivered_work_warns_exactly_once(
        self, notify_env, caplog,
    ) -> None:
        """(h) A genuinely undelivered work warns EXACTLY ONCE across
        the notifier AND the observer twin — the notifier owns the
        verdict, the twin consults it and stays silent.
        """
        wid = "genuinely-undelivered-work"

        with caplog.at_level(
            logging.INFO, logger="daemon.services.work_notifier",
        ):
            await _fire(notify_env, wid, "completed")
            # The observer twin fires for the SAME work_id right after
            # the notifier returned 0.
            _log_zero_watcher_terminal_verdict(
                work_id=wid, status="settled", terminal_status="completed",
            )

        pp1 = _pp1_records(caplog)
        assert len(pp1) == 1, (
            "the notifier AND the observer twin must produce EXACTLY ONE "
            "PP1 WARN between them; got "
            f"{[r.getMessage() for r in caplog.records]}"
        )
        msg = pp1[0].getMessage()
        assert wid[:8] in msg
        assert "status=completed" in msg
        assert "job_completed" in msg

    def test_twin_fallback_warns_exactly_once(self, caplog) -> None:
        """(i) The twin's FALLBACK case — ``notify_watchers`` returned 0
        WITHOUT a verdict (e.g. the missing-dependency early return) —
        still warns, and exactly once.
        """
        wid = "twin-fallback-work"

        with caplog.at_level(
            logging.WARNING,
            logger="daemon.services.job_feedback_observer",
        ):
            _log_zero_watcher_terminal_verdict(
                work_id=wid, status="settled", terminal_status="completed",
            )
            # A second carrier for the same work — still exactly one WARN.
            _log_zero_watcher_terminal_verdict(
                work_id=wid, status="settled", terminal_status="completed",
            )

        pp1 = _pp1_records(caplog)
        assert len(pp1) == 1, (
            "the twin's fallback WARN must fire EXACTLY ONCE per "
            f"work_id; got {[r.getMessage() for r in caplog.records]}"
        )
        msg = pp1[0].getMessage()
        assert wid[:8] in msg
        assert "status=settled" in msg
        assert "job_completed" in msg.lower()


# ── the per-work delivery ledger contract ──────────────────────────────


class TestDeliveredWorkLedger:
    def test_ledger_is_bounded_oldest_evicted(self) -> None:
        """The ledger is bounded: the OLDEST work entry is evicted first
        (a pathological flood cannot grow it without limit).
        """
        cap = wn._WORK_DELIVERED_REGISTRY_CAP
        for i in range(cap + 10):
            wn._record_work_claimed(f"work-{i}", [f"inst-{i}"])
            wn._record_work_delivered(f"work-{i}", f"inst-{i}")
        assert len(wn._WORK_DELIVERED_REGISTRY) == cap
        assert wn.was_work_delivered("work-0") is False, (
            "the oldest entry must be evicted first"
        )
        assert wn.was_work_delivered(f"work-{cap + 9}") is True

    def test_per_work_watcher_set_is_bounded(self) -> None:
        """The per-(work,watcher) shape must not leak unboundedly: the
        watcher-id set per work is capped, and an overflowed ledger is
        treated as NOT delivered (the conservative direction).
        """
        cap = wn._WORK_DELIVERED_LEDGER_MAX_WATCHERS
        for i in range(cap + 5):
            wn._record_work_claimed("bounded-work", [f"inst-{i}"])
            wn._record_work_delivered("bounded-work", f"inst-{i}")
        ledger = wn._WORK_DELIVERED_REGISTRY["bounded-work"]
        assert len(ledger.claimed) <= cap
        assert len(ledger.delivered) <= cap
        assert ledger.overflowed is True
        assert wn.was_work_delivered("bounded-work") is False, (
            "an overflowed ledger must never claim a delivery"
        )

    def test_helper_reports_unknown_and_empty_work_ids(self) -> None:
        assert wn.was_work_delivered("never-delivered") is False
        assert wn.was_work_delivered(None) is False
        assert wn.was_work_delivered("") is False
        assert wn.undelivered_watcher_count("never-delivered") == 0
        assert wn.work_verdict("never-delivered") is None

    def test_partial_delivery_is_not_a_delivery(self) -> None:
        """THE RAIL at the ledger level: claimed ⊆ delivered is the
        delivery criterion — one owed watcher keeps the work undelivered.
        """
        wn._record_work_claimed("partial-work", ["inst-a", "inst-b"])
        wn._record_work_delivered("partial-work", "inst-a")
        assert wn.was_work_delivered("partial-work") is False
        assert wn.undelivered_watcher_count("partial-work") == 1
        wn._record_work_delivered("partial-work", "inst-b")
        assert wn.was_work_delivered("partial-work") is True
        assert wn.undelivered_watcher_count("partial-work") == 0

    def test_verdict_registry_round_trips(self) -> None:
        assert wn.work_verdict("verdict-work") is None
        wn.record_work_verdict("verdict-work", "warned")
        assert wn.work_verdict("verdict-work") == "warned"
        wn.record_work_verdict("verdict-work", "duplicate")
        assert wn.work_verdict("verdict-work") == "duplicate"


# ── the observer-outbox TWIN ────────────────────────────────────────────


class TestObserverTwin:
    def test_twin_consults_the_same_verdict(self) -> None:
        """The twin imports the SAME helpers the notifier exposes (the
        observer module imports them lazily to keep the module-load
        graph acyclic) — one authority for the verdict.
        """
        src = _OBSERVER_SRC.read_text(encoding="utf-8")
        assert "work_verdict" in src, (
            "the observer twin must consult the notifier's verdict"
        )
        assert "from daemon.services.work_notifier import (" in src, (
            "the observer twin must import the SAME helpers the notifier "
            "exposes (daemon.services.work_notifier)"
        )
        for helper in (
            "take_zero_watcher_warn_slot",
            "undelivered_watcher_count",
            "work_verdict",
        ):
            assert helper in src, (
                f"the observer twin must use {helper!r} from the "
                "notifier's shared verdict surface"
            )

    def test_twin_is_silent_when_the_notifier_already_spoke(
        self, caplog,
    ) -> None:
        """SINGLE-WITNESS: when the notifier recorded a verdict for the
        work, the twin emits NOTHING (not a WARN, not an INFO).
        """
        wid = "observer-twin-silent"
        wn.record_work_verdict(wid, "duplicate")

        with caplog.at_level(
            logging.INFO, logger="daemon.services.job_feedback_observer",
        ):
            _log_zero_watcher_terminal_verdict(
                work_id=wid, status="settled", terminal_status="completed",
            )

        assert caplog.records == [], (
            "the twin must emit NOTHING when the notifier already "
            f"produced a verdict; got "
            f"{[r.getMessage() for r in caplog.records]}"
        )
