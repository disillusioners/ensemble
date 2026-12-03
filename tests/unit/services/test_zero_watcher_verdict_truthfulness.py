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
(f) a compensated retry that DELIVERS emits NO PP1 warn — the gap
    existed at the retry carrier's ENTRY but is CLOSED by that
    carrier's own delivery attempt, so neither carrier may announce
    it (re-pinned 2026-12-02, sfw-rail-fix-src: the pre-fix shape of
    this pin never reset ``enqueue_message``, so the retry failed
    again and its warn was genuine — it could not catch the blocker);
(g) a DELIVERED work emits NO PP1 WARN at either site;
(h) a genuinely undelivered work warns EXACTLY ONCE across the
    notifier AND the observer twin;
(i) the twin's FALLBACK case still warns — exactly once;
(j) THE BLOCKER REGRESSION (sfw-rail-fix-src): carrier #1 claims,
    fails, is S15-compensated (row restored); carrier #2 finds the
    watcher and DELIVERS → ZERO PP1 warn lines across BOTH carriers,
    exactly one delivery, and NO "duplicate terminal carrier after
    delivery" record (the old pre-loop rail position warned for
    exactly this shape — a FALSE "NOT being delivered" verdict for a
    work delivered in the same call, which also burned the
    once-per-work_id slot and stamped verdict="warned");
(k) THE COUNTERPART: a work genuinely undelivered after BOTH
    carriers (enqueue AND compensation UPSERT both throw — row gone)
    warns EXACTLY ONCE across both carriers, and the observer twin
    stays SILENT for that work_id (the notifier owns the verdict:
    "warned") — invoked only under the twin's real call-site
    precondition (``_notified_count == 0``);
(l) a gap that PERSISTS past the carrier's own delivery attempt
    (compensation restored the row, the retry failed again) still
    warns — ONCE, at the rail's MOVED emit site after the S15
    compensation block (failure visibility is never reduced);
(m) FINDING 4 (read-only rows), DOCUMENTED not changed: the ledger
    docstrings state the claimed/delivered ASYMMETRY exactly
    (``delivered`` records a successful terminal enqueue for EVERY
    notify-list row INCLUDING ``matching_readonly`` rows, which never
    enter ``claimed``), and a ``delivered`` entry for a NON-claimed
    id never makes ``was_work_delivered`` True nor changes
    ``undelivered_watcher_count``.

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


# ── (f) the RAIL: a compensated retry that DELIVERS emits NO warn ─────


class TestCompensatedRetryDeliveryClosesTheGap:
    @pytest.mark.asyncio
    async def test_compensated_retry_that_delivers_emits_no_pp1_warn(
        self, notify_env, caplog,
    ) -> None:
        """(f) THE RAIL, delivering side: carrier #1 PARTIAL-delivers
        (one watcher enqueued, the other failed + S15-compensated, row
        restored). Carrier #2's transport is HEALTHY again — it finds
        the restored row and DELIVERS. The gap existed at carrier #2's
        ENTRY but is CLOSED by carrier #2's own delivery attempt, so
        NO PP1 warn may fire across EITHER carrier.

        Re-pinned 2026-12-02 (sfw-rail-fix-src — the review blocker):
        the pre-fix shape of this pin never reset ``enqueue_message``,
        so carrier #2 failed again and its warn was genuine — the pin
        could not catch the false-warn blocker. The OLD rail position
        (before the notify loop) would announce carrier #2's
        entry-outstanding gap BEFORE the very delivery that closes it,
        burn the once-per-work_id slot and stamp verdict="warned" over
        a DELIVERED work. With the side effect reset: the second fire
        returns 1, both carriers are PP1-silent, and the work reads
        DELIVERED.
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

            # THE FIX UNDER TEST: carrier #2's transport is healthy
            # again (the side effect is RESET) — the compensated retry
            # DELIVERS this time.
            notify_env["instance_manager"].enqueue_message = AsyncMock(
                return_value=MagicMock(message_id="msg-ok"),
            )
            second = await _fire(notify_env, wid, "completed")

        assert second == 1, (
            "carrier #2 must find the restored watcher and DELIVER — "
            "the compensated retry succeeds"
        )
        pp1 = _pp1_records(caplog)
        assert pp1 == [], (
            "a gap CLOSED by this carrier's own delivery attempt must "
            "NOT be announced — ZERO PP1 records across BOTH carriers "
            f"(the false-warn blocker); got "
            f"{[r.getMessage() for r in pp1]}"
        )
        assert wn.was_work_delivered(wid) is True, (
            "every claimed watcher was delivered — the work reads "
            "DELIVERED"
        )
        assert wn.undelivered_watcher_count(wid) == 0, (
            "nothing is owed anymore — the gap is closed"
        )
        assert wn.work_verdict(wid) is None, (
            "no warn fired, so the notifier recorded NO verdict — the "
            "once-per-work_id slot is NOT burned and the observer twin "
            "keeps its genuine-gap fallback"
        )


# ── (j)/(k)/(l) the RAIL blocker regression + the genuine gap ─────────


class TestRailAnnouncesOnlyPersistentGaps:
    """The rail warns ONLY for a gap that PERSISTS past this carrier's
    own delivery attempt — never for one the carrier closes.
    """

    @pytest.mark.asyncio
    async def test_compensated_carrier_then_delivering_carrier_no_pp1(
        self, notify_env, caplog,
    ) -> None:
        """(j) THE BLOCKER REGRESSION PIN — the pin that would have
        caught the review blocker.

        Carrier #1 claims the ONLY watcher W → the enqueue throws →
        the S15 compensation RESTORES the row. Carrier #2 finds the
        watcher and DELIVERS. The OLD rail position (before the notify
        loop) saw ``claimed={W}`` not a subset of ``delivered={}`` at
        carrier #2's ENTRY and emitted the pinned PP1 WARN for a work
        that IS delivered moments later in the same call — burning the
        once-per-work_id slot and stamping verdict="warned". Assert:
        ZERO PP1 warn lines across BOTH carriers, exactly ONE
        delivery, and NO "duplicate terminal carrier after delivery"
        record.
        """
        wid = "rail-blocker-work"
        inst = "inst-watcher-rail-blocker"
        _arm_watch(notify_env, wid, inst)
        notify_env["instance_manager"].enqueue_message = AsyncMock(
            side_effect=RuntimeError("enqueue boom"),
        )

        with caplog.at_level(
            logging.INFO, logger="daemon.services.work_notifier",
        ):
            first = await _fire(notify_env, wid, "completed")
            assert first == 0, (
                "carrier #1's enqueue threw — nothing was delivered"
            )
            assert wn.was_work_delivered(wid) is False, (
                "a compensated enqueue never marks the work delivered"
            )
            assert wn.undelivered_watcher_count(wid) == 1, (
                "the claimed-but-compensated watcher stays on the books"
            )
            assert len(
                notify_env["watcher_repo"].get_watchers_for_job(wid)
            ) == 1, "the S15 compensation must put the row back"

            # Carrier #2: healthy transport (the side effect is RESET)
            # — the restored row is found and DELIVERED.
            notify_env["instance_manager"].enqueue_message = AsyncMock(
                return_value=MagicMock(message_id="msg-ok"),
            )
            second = await _fire(notify_env, wid, "completed")

        assert second == 1, (
            "carrier #2 must find the restored watcher and deliver — "
            "exactly one delivery across both carriers"
        )
        pp1 = _pp1_records(caplog)
        assert pp1 == [], (
            "ZERO PP1 warn lines across BOTH carriers — a gap carrier "
            "#2 closes by its own delivery must never be announced "
            f"(the review blocker); got "
            f"{[r.getMessage() for r in pp1]}"
        )
        assert _distinct_records(caplog) == [], (
            "carrier #2 found a watcher, so it must NOT take the "
            "zero-watcher duplicate-carrier path either"
        )
        assert wn.was_work_delivered(wid) is True
        assert wn.work_verdict(wid) is None, (
            "no verdict was produced — the once-per-work_id slot is "
            "NOT burned by a false warn"
        )
        assert wid not in wn._PP1_ZERO_WATCHER_WARN_SEEN, (
            "the once-per-work_id dedupe slot was never consumed for "
            "this work — a LATER genuine gap would still be announced"
        )

    @pytest.mark.asyncio
    async def test_genuine_gap_row_gone_warns_once_and_twin_silent(
        self, notify_env, caplog, monkeypatch,
    ) -> None:
        """(k) THE COUNTERPART PIN: a work genuinely undelivered after
        BOTH carriers warns EXACTLY ONCE across both carriers, and the
        observer twin stays SILENT for that work_id (the notifier owns
        the verdict: ``"warned"``).

        Mechanism mirrors the stronger (e) pin: carrier #1 claims W,
        the enqueue throws AND the compensation UPSERT throws too, so
        the row is genuinely GONE. Carrier #2 finds ZERO watchers →
        the truthful-verdict gate warns (nothing was ever delivered).
        The twin is invoked ONLY under its real call-site precondition
        (``_notified_count == 0`` for a terminal per-kind status —
        ``job_feedback_observer.py``) and emits NOTHING.
        """
        wid = "rail-genuine-gap-work"
        inst = "inst-watcher-rail-genuine-gap"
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
            first = await _fire(notify_env, wid, "completed")
            assert first == 0
            assert wn.was_work_delivered(wid) is False
            assert wn.undelivered_watcher_count(wid) == 1
            # The compensation UPSERT failed — the row is genuinely
            # gone (the stronger (e) pin's mechanism).
            assert notify_env["watcher_repo"].get_watchers_for_job(wid) == []

            # Carrier #2: enqueue fails again, but there is no row to
            # claim — it finds ZERO watchers.
            second = await _fire(notify_env, wid, "completed")

        # The observer twin's REAL call-site precondition: the verdict
        # site fires only when notify returned 0 for a terminal status.
        assert second == 0
        _log_zero_watcher_terminal_verdict(
            work_id=wid, status="completed", terminal_status="completed",
        )

        pp1 = _pp1_records(caplog)
        assert len(pp1) == 1, (
            "the genuine gap must warn EXACTLY ONCE across both "
            f"carriers AND the twin; got "
            f"{[r.getMessage() for r in caplog.records]}"
        )
        msg = pp1[0].getMessage()
        assert wid[:8] in msg
        assert "undelivered_watchers=1" in msg, (
            "the WARN must name the still-outstanding earlier-claimed "
            f"watcher count: {msg!r}"
        )
        assert _distinct_records(caplog) == [], (
            "a NEVER-delivered work must not take the duplicate path"
        )
        assert wn.work_verdict(wid) == "warned", (
            "the notifier owns the verdict — that is exactly why the "
            "twin stayed silent"
        )

    @pytest.mark.asyncio
    async def test_persistent_gap_warns_at_the_moved_emit_site(
        self, notify_env, caplog,
    ) -> None:
        """(l) A gap that PERSISTS past the carrier's own delivery
        attempt still warns — ONCE, at the rail's MOVED emit site
        (after the notify loop AND the S15 compensation block).

        Carrier #1 claims W, the enqueue throws, the compensation
        SUCCEEDS (row restored). Carrier #2's enqueue throws AGAIN and
        the compensation restores again — the work is still genuinely
        undelivered. Carrier #1's entry set was EMPTY (nothing claimed
        yet — it is the FIRST carrier, it owns the gap and the sweep /
        retry own its delivery), so carrier #1 stays silent; carrier
        #2's ENTRY set was ``{W}`` and W is STILL outstanding after
        its attempt → the rail announces it exactly once. The twin is
        invoked under its real precondition (``_notified_count == 0``)
        and stays silent — the notifier already recorded "warned".
        """
        wid = "rail-persistent-gap-work"
        inst = "inst-watcher-rail-persistent"
        _arm_watch(notify_env, wid, inst)
        notify_env["instance_manager"].enqueue_message = AsyncMock(
            side_effect=RuntimeError("enqueue boom"),
        )

        with caplog.at_level(
            logging.INFO, logger="daemon.services.work_notifier",
        ):
            first = await _fire(notify_env, wid, "completed")
            assert first == 0
            assert len(
                notify_env["watcher_repo"].get_watchers_for_job(wid)
            ) == 1, "carrier #1's compensation restored the row"

            # Carrier #2: the enqueue throws again — the gap persists.
            second = await _fire(notify_env, wid, "completed")

        assert second == 0, (
            "carrier #2's enqueue threw too — the work is still "
            "undelivered"
        )
        pp1 = _pp1_records(caplog)
        assert len(pp1) == 1, (
            "the persistent gap must warn EXACTLY ONCE — at carrier "
            f"#2's moved emit site; got "
            f"{[r.getMessage() for r in caplog.records]}"
        )
        msg = pp1[0].getMessage()
        assert wid[:8] in msg
        assert "undelivered_watchers=1" in msg, (
            "the WARN must name the still-outstanding earlier-claimed "
            f"watcher count: {msg!r}"
        )
        assert _distinct_records(caplog) == []
        assert wn.work_verdict(wid) == "warned"

        # The twin under its REAL call-site precondition — silent.
        _log_zero_watcher_terminal_verdict(
            work_id=wid, status="completed", terminal_status="completed",
        )
        assert len(_pp1_records(caplog)) == 1, (
            "the twin must stay silent — the notifier owns the verdict"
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


# ── (m) FINDING 4 (read-only rows): the DOCUMENTED asymmetry ───────────


class TestLedgerReadonlyAsymmetryDocs:
    """FINDING 4 (2026-12-02, sfw-rail-fix-src — DOCUMENT, do not
    change behaviour): the ledger's INVARIANTS docstring claimed a
    read-only (``matching_readonly``) delivery "is not recorded" —
    FALSE for the ``delivered`` set: the notify loop records a
    successful TERMINAL enqueue for EVERY notify-list row, including
    read-only rows, while ``claimed`` only ever holds CAS winners.
    These pins hold the DOCSTRING to the true asymmetry and hold the
    LEDGER to the claim-sided criterion. The recording behaviour, the
    verdict criterion, and ``was_work_delivered`` semantics are NOT
    changed by this module.
    """

    def test_ledger_invariant_docstring_states_the_readonly_asymmetry(
        self,
    ) -> None:
        """(m, source level) The ledger INVARIANTS block (and the
        ``was_work_delivered`` docstring) state the claimed/delivered
        ASYMMETRY exactly, and the FALSE claim ("is not recorded") is
        gone.
        """
        src = _NOTIFIER_SRC.read_text(encoding="utf-8")
        assert "INCLUDING ``matching_readonly``" in src, (
            "the ledger INVARIANTS block must state that ``delivered`` "
            "records a successful terminal enqueue for EVERY "
            "notify-list row INCLUDING read-only rows (finding 4)"
        )
        assert "read-only-ONLY delivery" in src, (
            "the docstrings must name the read-only-ONLY delivery case "
            "the claim-sided criterion refuses to call delivered"
        )
        assert "CLAIM-SIDED" in src, (
            "the delivery criterion must be documented as CLAIM-SIDED"
        )
        assert "and is not recorded" not in src, (
            "the FALSE claim (a read-only delivery 'is not recorded') "
            "must be gone — the notify loop records a successful "
            "terminal enqueue for EVERY notify-list row"
        )

    def test_delivered_only_id_is_never_a_delivery_verdict(self) -> None:
        """(m, ledger level) A successful terminal enqueue recorded for
        a NON-claimed id (the ``matching_readonly`` shape) must NOT
        make ``was_work_delivered`` True and must NOT change
        ``undelivered_watcher_count``.
        """
        wid = "readonly-only-delivery-work"
        wn._record_work_delivered(wid, "inst-readonly-never-claimed")
        assert wn.was_work_delivered(wid) is False, (
            "a ``delivered`` entry for a never-claimed id must NOT "
            "make the work delivered — the criterion is CLAIM-SIDED "
            "(``claimed`` is empty)"
        )
        assert wn.undelivered_watcher_count(wid) == 0, (
            "a never-claimed id is NOT an owed watcher — the "
            "undelivered count is unchanged by the read-only recording"
        )
        # With a claimed-but-owed id also present, the read-only
        # recording neither helps nor hurts the verdict.
        wn._record_work_claimed(wid, ["inst-claimed-owed"])
        assert wn.was_work_delivered(wid) is False
        assert wn.undelivered_watcher_count(wid) == 1
        wn._record_work_delivered(wid, "inst-claimed-owed")
        assert wn.was_work_delivered(wid) is True
        assert wn.undelivered_watcher_count(wid) == 0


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
